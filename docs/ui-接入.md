# UI 接入（前端 小溪 看）

> 前端按 **React + TypeScript + Vite + MapLibre GL JS** 完整架构搭建，替换 `demo/static/index.html`（过渡兜底）。
>
> 进度标注：`✅ web/ 骨架已建，UI 待实现`。后端接口以 [`docs/接口契约.md`](接口契约.md) 为准。

## 1. 工程初始化

```bash
# 在仓库根目录创建前端工程（目录名 web/）
npm create vite@latest web -- --template react-ts
cd web
npm install
npm install maplibre-gl
npm run dev   # 开发服务器，默认 http://localhost:5173
```

### 目录约定

```text
web/
├── src/
│   ├── api/            # fetch 封装，每个后端接口一个函数（对应接口契约）
│   │   ├── http.ts     # 基础 fetch + 错误处理 + label 解析
│   │   ├── photos.ts   # /api/photos、/api/state
│   │   ├── routes.ts   # /api/routes、/api/map-data
│   │   ├── notebook.ts # /api/notebook
│   │   ├── rag.ts      # /api/documents、/api/ask
│   │   └── hazards.ts  # /api/hazards
│   ├── components/     # 地图、照片上传、野簿、问答、危险标记组件
│   ├── pages/          # 页面级组合
│   ├── types/          # TS 类型，与接口契约字段一一对应
│   ├── App.tsx
│   └── main.tsx
├── index.html
├── package.json
└── vite.config.ts
```

## 2. MapLibre GL JS 接入

### 地图初始化

```ts
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";

const map = new maplibregl.Map({
  container: "map",
  style: {
    version: 8,
    sources: {
      // 底图源：Natural Earth / OSM（离线打包用 PMTiles，见数据资料.md）
      base: { type: "raster", tiles: ["...底图瓦片地址..."], tileSize: 256 },
    },
    layers: [{ id: "base", type: "raster", source: "base" }],
  },
  center: [110.12, 34.25],
  zoom: 11,
});
```

### GeoJSON 图层（数据来自 `GET /api/map-data`）

```ts
map.addSource("strataward", { type: "geojson", data: featureCollection });

// 轨迹（LineString）
map.addLayer({ id: "tracks", type: "line", source: "strataward",
  filter: ["==", ["get", "type"], "route"], paint: { "line-color": "#0a84ff", "line-width": 3 } });

// 站点 / 照片 / 危险标记（Point）
map.addLayer({ id: "points", type: "circle", source: "strataward",
  filter: ["in", ["get", "type"], "literal", ["station", "photo", "hazard"]],
  paint: { "circle-radius": 6, "circle-color": "#ff9500" } });
```

**约定**：
- 坐标顺序 `[经度, 纬度]`（后端已按此输出，前端不要反）。
- 图层按 `properties.type` 区分：`route` / `station` / `photo` / `hazard`。
- 每个 feature 的 `properties` 都带 `label: "示例数据非真实实测"`，弹窗必须显示它。

## 3. 对接后端

### 开发代理

开发时 Vite 把 `/api` 和 `/samples` 代理到后端 8000，避免跨域：

```ts
// vite.config.ts
export default defineConfig({
  server: { proxy: { "/api": "http://127.0.0.1:8000", "/samples": "http://127.0.0.1:8000" } },
});
```

### 基础 fetch 封装

```ts
// api/http.ts
export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(body?.detail ?? `请求失败 ${res.status}`);
  }
  return res.json();
}
```

### multipart 上传（照片 / 路线 / 资料）

```ts
// api/photos.ts
export async function uploadPhoto(file: File) {
  const form = new FormData();
  form.append("file", file);
  return request("/api/photos", { method: "POST", body: form });
}
```

### 错误码展示（看懂失败提示）

| 状态码 | 含义 | 前端展示 |
| --- | --- | --- |
| 400 | 校验失败（格式/编码/坐标/空文件） | 直接展示 `detail` |
| 404 | 资源不存在（路线 id） | 「路线不存在」 |
| 409 | 达到上限（照片 100 / 路线 10 / 资料 23 / 危险 200） | 展示 `detail`；SQLite 持久化、重启不会清空，文案提示「备份后清理运行数据库 demo/data/strataward.db」。路线可调用 `DELETE /api/routes/{id}` 释放槽位 |
| 413 | 文件过大 / 片段过多 | 展示 `detail` |

**所有失败提示直接显示后端 `detail` 原文，不要吞掉**——评委要看「失败提示是否友好」这条验收。

## 4. 页面与验收对应

| 页面/组件 | 对应接口 | 验收点 |
| --- | --- | --- |
| 地图总览 | `GET /api/map-data` | 轨迹/站点/照片/危险标记四类图层正确渲染，弹窗显示「示例数据非真实实测」 |
| 照片上传 | `POST /api/photos` | 有 GPS 上图、无 GPS 提示「待补录」 |
| 路线导入 | `POST /api/routes`（multipart 带 `coord_sys`） | KML/KMZ 导入后地图显示轨迹与站点；坐标系按用户声明转换，不猜 |
| 路线维护 | `GET /api/routes/{id}/archive`、`DELETE /api/routes/{id}` | 可下载归档原件（核对 `X-Content-SHA256`）、删除路线并即时刷新地图/列表 |
| 野簿 | `POST /api/notebook` | 生成野簿、刷新/重启后仍可查 |
| 问答 | `POST /api/ask` | 回答带引用，引用可定位原文 |
| 危险标记 | `POST /api/hazards` + `GET /api/hazards` | 增查闭环 |

## 5. 讲稿与演示要求（前端主讲）

- 讲稿**只写已验收能力**——demo 没跑通的（向量检索、团队共享、Ollama 起草）讲稿里不宣称「已实现」。
- 演示顺序按主线走：导入奥维 → 地图显示 → 传照片 → 野簿记录 → 刷新重启可查 → 问答引用。
- 现场演示用**锁定版本**（D10 起），不在演示前改代码。
