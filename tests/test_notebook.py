"""野簿接口回归：合成数据、临时 SQLite，不依赖 HTTP 客户端。"""
import asyncio
import json
import sqlite3
import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from demo import db, storage
from demo.routers.notebook import generate_notebook


class NotebookTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        folder = stack.enter_context(TemporaryDirectory())
        stack.enter_context(patch.object(db, "DB_PATH", Path(folder) / "test.db"))
        stack.enter_context(patch.object(db, "INDEX", {}))
        # 模拟旧库，再导入会初始化存储的 demo.app。
        with db.database(write=True) as conn:
            for statement in db.SCHEMA:
                if "notebook" not in statement:
                    conn.execute(statement)
            conn.execute("INSERT INTO meta VALUES ('notebook', '旧版正文')")
            conn.executemany(
                "INSERT INTO photos (id, name, gps_lat, gps_lon) VALUES (?, ?, ?, ?)",
                [("a", "甲.jpg", 30, 120), ("b", "乙.png", 30, 120),
                 ("c", "丙.jpg", None, None), ("d", "丁.jpg", 30.00000001, 120),
                 ("e", "戊.jpg", 95, 120)],
            )
        from demo.app import app, get_state

        storage.initialize_storage()
        self.app = app
        self.state = get_state

    def add_routes(self):
        with db.database(write=True) as conn:
            conn.executemany(
                "INSERT INTO routes (id, name, track_point_count) VALUES (?, ?, 0)",
                [("r1", "路线一"), ("r2", "路线二")],
            )
            conn.executemany(
                "INSERT INTO stations (id, route_id, name, lat, lon, alt) "
                "VALUES (?, ?, '点位', 1, 2, 0)",
                [("s1", "r1"), ("s2", "r2")],
            )

    def post(self, payload=b"", status=200):
        # 直接走 ASGI，区分完全无请求体、JSON null 和空对象。
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        scope = {
            "type": "http", "method": "POST", "path": "/api/notebook",
            "headers": [(b"content-type", b"application/json")], "query_string": b"",
        }
        events = []

        async def receive():
            return {"type": "http.request", "body": body}

        async def send(event):
            events.append(event)

        asyncio.run(self.app(scope, receive, send))
        self.assertEqual(events[0]["status"], status, events)
        data = json.loads(events[-1]["body"])
        if status == 200:
            self.assertEqual(data["label"], "示例数据非真实实测")
            self.assertEqual(data["notebook"], data["record"]["markdown"])
            return data["record"]
        self.assertIn("detail", data)

    def test_upgrade_legacy_and_empty_body(self):
        self.assertEqual(self.state()["notebook"], "旧版正文")
        self.assertEqual(self.state()["notebook_records"], [])
        self.post(status=400)
        self.assertEqual(self.state()["notebook"], "旧版正文")
        self.add_routes()
        legacy = self.post()
        self.assertEqual(legacy["photo_ids"], ["a", "b", "c", "d", "e"])
        self.assertIsNone(legacy["route_id"])
        self.assertIsNone(legacy["station_id"])
        for text in ("路线一", "路线二", "点位", "KML 高程值 0", "未自动关联"):
            self.assertIn(text, legacy["markdown"])
        empty = self.post({})
        self.assertIsNone(empty["date"])
        self.assertEqual(empty["date_source"], "unknown")
        self.assertEqual(empty["photo_ids"], [])
        self.assertEqual(
            empty["missing_fields"], ["date", "route_id", "station_id", "photo_ids", "observation"],
        )
        self.assertIn("日期：待补录", empty["markdown"])
        self.assertEqual(self.state()["notebook_records"], [empty, legacy])

    def test_associations_and_edit_survive_restart(self):
        self.add_routes()
        self.assertEqual(self.state()["routes"][0]["stations"][0]["id"], "s1")
        first = self.post({
            "date": "2024-02-29", "route_id": "r1", "station_id": "s1",
            "photo_ids": ["b", "c", "a", "b"], "observation": "层面平直",
        })
        self.assertEqual(first["photo_ids"], ["b", "c", "a"])
        self.assertEqual(first["missing_fields"], [])
        self.assertEqual(first["date_source"], "manual")
        self.assertEqual(first["reference_coordinate"], {
            "lat": 30, "lon": 120, "source_photo_ids": ["b", "a"],
        })
        for text in ("点位", "s1", "路线一", "r1", "层面平直", "甲.jpg", "乙.png", "丙.jpg",
                     "无可用 GPS，待补录", "来源照片编号：b, a", "非站点实测坐标"):
            self.assertIn(text, first["markdown"])
        self.assertNotIn("丁.jpg", first["markdown"])
        self.assertNotIn("## 待补录\n无", first["markdown"])
        second = self.post({"photo_ids": ["d"]})
        text = "  # 复核\r\n\n现场手改  \n"
        edited = self.post({"record_id": first["id"], "markdown": text})
        self.assertEqual(edited, first | {"markdown": text, "updated_at": edited["updated_at"]})
        storage.initialize_storage()
        state = self.state()
        self.assertEqual(state["notebook_records"], [edited, second])
        self.assertEqual(state["notebook"], text)
        self.assertEqual(state["routes"][0]["stations"][0]["id"], "s1")
        self.assertIsNone(state["photos"][2]["gps"])

    def test_reference_requires_two_distinct_matching_valid_photos(self):
        for ids in (["a"], ["a", "a"], ["c"], ["c", "a"], ["a", "e"]):
            with self.subTest(ids=ids):
                record = self.post({"photo_ids": ids})
                self.assertIsNone(record["reference_coordinate"])
                self.assertIn("不足两张", record["markdown"])
        conflict = self.post({"photo_ids": ["a", "b", "d"]})
        self.assertIsNone(conflict["reference_coordinate"])
        self.assertIn("坐标不一致", conflict["markdown"])

    def test_invalid_requests_cannot_change_state(self):
        self.add_routes()
        record_id = self.post({"photo_ids": ["a"]})["id"]
        before = self.state()
        for invalid in (
            None, [], {"unknown": True}, {"station_id": "s1"}, {"route_id": 1},
            {"route_id": "r1", "station_id": "s2"}, {"photo_ids": "a"}, {"photo_ids": [[1]]},
            {"observation": 1}, {"date": "2024-02-30"}, {"date_source": "manual"},
            {"date": "2024-01-01", "date_source": "unknown"}, {"markdown": "仅正文"},
            {"record_id": record_id}, {"record_id": record_id, "markdown": "   "},
            {"record_id": record_id, "markdown": "改", "photo_ids": []},
        ):
            with self.subTest(invalid=invalid):
                self.post(invalid, 400)
        for missing in (
            {"route_id": "x"}, {"route_id": "r1", "station_id": "x"},
            {"photo_ids": ["a", "x"]}, {"record_id": "x", "markdown": "改"},
        ):
            self.post(missing, 404)
        self.post(b"{", 422)
        self.assertEqual(self.state(), before)

    def test_failed_meta_write_rolls_back_record_and_links(self):
        first = self.post({"photo_ids": ["a"]})
        before = self.state()
        with db.database(write=True) as conn:
            conn.execute("""
                CREATE TRIGGER reject_meta BEFORE INSERT ON meta
                BEGIN SELECT RAISE(ABORT, 'test rollback'); END
            """)
        for data in ({"photo_ids": ["a", "b"]}, {"record_id": first["id"], "markdown": "改"}):
            with self.assertRaises(sqlite3.IntegrityError):
                generate_notebook(data)
        self.assertEqual(self.state(), before)
        with db.database() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM notebook_photos").fetchone()[0], 1)
