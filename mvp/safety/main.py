import json
import sqlite3
import uuid
from datetime import datetime, timezone


LOCAL_SCHEMA = """
CREATE TABLE drafts (
    draft_id TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('draft', 'pending_sync', 'submitted')
    ),
    submission_id TEXT UNIQUE,
    shared_id TEXT,
    CHECK (
        (status = 'draft' AND submission_id IS NULL AND shared_id IS NULL)
        OR
        (status = 'pending_sync' AND submission_id IS NOT NULL AND shared_id IS NULL)
        OR
        (status = 'submitted' AND submission_id IS NOT NULL AND shared_id IS NOT NULL)
    )
);
"""

CACHE_SCHEMA = """
CREATE TABLE marker_cache (
    shared_id TEXT PRIMARY KEY,
    snapshot_json TEXT NOT NULL
);
"""

SHARED_SCHEMA = """
CREATE TABLE markers (
    shared_id TEXT PRIMARY KEY,
    submission_id TEXT NOT NULL UNIQUE,
    payload_json TEXT NOT NULL,
    submitted_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('submitted', 'verified', 'resolved')
    )
);
"""


class SubmissionConflict(Exception):
    """同一个 submission_id 对应了不同的内容。"""


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def open_db(uri):
    db = sqlite3.connect(uri, uri=True)
    db.row_factory = sqlite3.Row
    return db


def new_id():
    return str(uuid.uuid4())


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def encode(data):
    # 固定键顺序和分隔符，使 JSON 对象的键顺序不影响幂等比较。
    return json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False,
    )


def make_marker(kind, observed_at, description, lat, lon, location_source):
    observed = datetime.fromisoformat(observed_at)
    if observed.utcoffset() is None:
        raise ValueError("观察时间必须包含时区")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("坐标超出范围")
    return {
        "type": kind,
        "observed_at": observed.isoformat(),
        "description": description,
        "lat": lat,
        "lon": lon,
        "location_source": location_source,
    }


def create_draft(db, marker):
    draft_id = new_id()
    with db:
        db.execute(
            "INSERT INTO drafts (draft_id, payload_json, status) VALUES (?, ?, 'draft')",
            (draft_id, encode(marker)),
        )
    return draft_id


def queue_submission(db, draft_id):
    # 先提交本地事务，再尝试共享写入；重试只读已保存的 ID 和内容。
    with db:
        changed = db.execute(
            """UPDATE drafts SET status = 'pending_sync', submission_id = ?
               WHERE draft_id = ? AND status = 'draft'""",
            (new_id(), draft_id),
        )
        require(changed.rowcount == 1, "只有草稿可以进入待同步状态")


def load_pending(db, draft_id):
    row = db.execute(
        """SELECT submission_id, payload_json FROM drafts
           WHERE draft_id = ? AND status = 'pending_sync'""",
        (draft_id,),
    ).fetchone()
    require(row is not None, "没有找到待同步草稿")
    return row["submission_id"], json.loads(row["payload_json"])


def submit_shared(db, submission_id, marker):
    payload_json = encode(marker)
    # 唯一约束处理竞争；插入和读取原记录在同一个事务中。
    with db:
        db.execute(
            """INSERT INTO markers
                   (shared_id, submission_id, payload_json, submitted_at, status)
               VALUES (?, ?, ?, ?, 'submitted')
               ON CONFLICT(submission_id) DO NOTHING""",
            (new_id(), submission_id, payload_json, utc_now()),
        )
        row = db.execute(
            """SELECT shared_id, submission_id, submitted_at, payload_json
               FROM markers WHERE submission_id = ?""",
            (submission_id,),
        ).fetchone()
        if row["payload_json"] != payload_json:
            raise SubmissionConflict("同一 submission_id 的内容不一致")
        # 回执只包含首次写入的固定字段，不混入可变化的核实状态。
        receipt = {key: row[key] for key in ("shared_id", "submission_id", "submitted_at")}
    return receipt


def confirm_local(db, draft_id, receipt):
    with db:
        changed = db.execute(
            """UPDATE drafts SET status = 'submitted', shared_id = ?
               WHERE draft_id = ? AND submission_id = ? AND status = 'pending_sync'""",
            (receipt["shared_id"], draft_id, receipt["submission_id"]),
        )
        require(changed.rowcount == 1, "回执与待同步草稿不匹配")


def read_into_b(local_b, shared_b, shared_id):
    row = shared_b.execute(
        "SELECT payload_json, status FROM markers WHERE shared_id = ?", (shared_id,)
    ).fetchone()
    if row is None:
        return None
    snapshot = {
        **json.loads(row["payload_json"]),
        "shared_id": shared_id,
        "status": row["status"],
    }
    with local_b:
        local_b.execute(
            """INSERT INTO marker_cache (shared_id, snapshot_json) VALUES (?, ?)
               ON CONFLICT(shared_id) DO UPDATE SET snapshot_json = excluded.snapshot_json""",
            (shared_id, encode(snapshot)),
        )
    cached = local_b.execute(
        "SELECT snapshot_json FROM marker_cache WHERE shared_id = ?", (shared_id,)
    ).fetchone()
    return json.loads(cached["snapshot_json"])


def update_shared_status(db, shared_id, target):
    if target not in ("verified", "resolved"):
        raise ValueError("目标状态必须是 verified 或 resolved")
    with db:
        changed = db.execute(
            "UPDATE markers SET status = ? WHERE shared_id = ? AND status = 'submitted'",
            (target, shared_id),
        )
        if changed.rowcount != 1:
            raise ValueError("只有已提交的标记可以被核实或解除")


def shared_count(db):
    return db.execute("SELECT COUNT(*) FROM markers").fetchone()[0]


def main():
    # 三个独立的命名内存库。A 和 B 各用自己的共享库连接。
    run_id = new_id()
    uri_a = f"file:{run_id}_a?mode=memory&cache=shared"
    uri_b = f"file:{run_id}_b?mode=memory&cache=shared"
    uri_shared = f"file:{run_id}_shared?mode=memory&cache=shared"

    local_a = open_db(uri_a)
    local_b = open_db(uri_b)
    shared_b = open_db(uri_shared)
    try:
        local_a.executescript(LOCAL_SCHEMA)
        local_b.executescript(CACHE_SCHEMA)
        shared_b.executescript(SHARED_SCHEMA)

        marker = make_marker(
            "落石", "2026-06-01T09:30:00+08:00", "演示：碎石覆盖部分步道。",
            0.0, 0.0, "手动标点（演示坐标）",
        )
        draft_id = create_draft(local_a, marker)
        require(shared_count(shared_b) == 0, "B 不应看到 A 的草稿")

        queue_submission(local_a, draft_id)
        require(shared_count(shared_b) == 0, "共享写入前 B 不应看到待同步标记")

        shared_a = open_db(uri_shared)
        try:
            original = submit_shared(shared_a, *load_pending(local_a, draft_id))
        finally:
            shared_a.close()
        # 模拟共享事务已提交，但 A 在更新本地状态前断开。
        # original 只供演示断言使用；A 的重试只��赖本地待同步记录。
        submission_id, saved_marker = load_pending(local_a, draft_id)
        visible = read_into_b(local_b, shared_b, original["shared_id"])
        require(
            visible == {**marker, "shared_id": original["shared_id"], "status": "submitted"},
            "B 应读取同一 shared_id 和原始内容，且状态仅为已提交",
        )

        shared_a = open_db(uri_shared)
        try:
            retried = submit_shared(shared_a, submission_id, saved_marker)
            require(retried == original, "重试未返回首次写入的回执")
            require(shared_count(shared_b) == 1, "重试产生了重复记录")
            confirm_local(local_a, draft_id, retried)

            try:
                submit_shared(
                    shared_a, submission_id, {**saved_marker, "description": "不同内容"}
                )
            except SubmissionConflict:
                pass
            else:
                raise RuntimeError("同 ID 不同内容应返回冲突")
            require(shared_count(shared_b) == 1, "冲突请求改变了共享记录数")
            require(
                read_into_b(local_b, shared_b, original["shared_id"]) == visible,
                "冲突请求修改了原记录",
            )

            update_shared_status(shared_b, original["shared_id"], "verified")
            require(
                read_into_b(local_b, shared_b, original["shared_id"])["status"] == "verified",
                "B 未读到已核实状态",
            )
            require(
                submit_shared(shared_a, submission_id, saved_marker) == original,
                "核实后重试不应改变原回执",
            )
            require(
                read_into_b(local_b, shared_b, original["shared_id"])["status"] == "verified",
                "重试不应将已核实状态重置为已提交",
            )

            # 用第二条标记验证 submitted → resolved 分支。
            second_marker = {**marker, "type": "滑坡", "description": "演示：步道边坡滑塌。"}
            second_draft = create_draft(local_a, second_marker)
            queue_submission(local_a, second_draft)
            second = submit_shared(shared_a, *load_pending(local_a, second_draft))
            confirm_local(local_a, second_draft, second)
            update_shared_status(shared_b, second["shared_id"], "resolved")
            require(
                read_into_b(local_b, shared_b, second["shared_id"])["status"] == "resolved",
                "B 未读到已解除状态",
            )
            try:
                update_shared_status(shared_b, second["shared_id"], "verified")
            except ValueError:
                pass
            else:
                raise RuntimeError("不应允许从已解除切换为已核实")

            local = local_a.execute(
                "SELECT status, shared_id FROM drafts WHERE draft_id = ?", (draft_id,)
            ).fetchone()
            require(
                tuple(local) == ("submitted", original["shared_id"]),
                "A 的本地同步状态不正确",
            )
        finally:
            shared_a.close()

        print("=== 危险标记共享 MVP 验证报告 ===")
        print(f"[通过] 双端共享：草稿和待同步标记不可见；B 读到 {original['shared_id']}")
        print("[通过] 断线幂等：同 ID 同内容仅写一条并返回原回执；同 ID 异内容冲突")
        print("[通过] 状态机：已提交不等于已核实；已核实、已解除两条分支均通过")
        print("[缺数据] 脱敏危险标记样例、真实双端部署环境、权限模型")
        print("[难点] 共享状态机、断线幂等、位置来源可信度、严重程度与可信度分离")
    finally:
        shared_b.close()
        local_b.close()
        local_a.close()


if __name__ == "__main__":
    main()