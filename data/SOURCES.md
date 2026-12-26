# GeoIntern-Agent：公开数据源与可导入 Demo

**建议首版 GitHub 仓库只提交三类数据：Natural Earth 小范围底图、下文的原创地质 Markdown、下文的示意 KML。** 需要真实高程时，再加入一小块许可已核对的 NASA SRTM 数据；需要真实步道时，单独引入 OSM 数据并保留 ODbL 声明。不要把在线地图服务的瓦片缓存提交到仓库。

## 1. 公开数据源清单

- **✅ 可入库**：表中指定的数据产品可用于公开项目，仍须履行对应许可义务。
- **🟨 逐件核验**：目录、机构或平台的公开访问不等于具体文件可再分发。核验前不提交 GitHub；只有条款允许时才做内部测试。
- **🌐 仅在线接入**：可以按服务政策调用，不把服务返回的瓦片批量下载为离线包。
- 注册下载账号与申请授权是两回事；如果某个产品需要单独批准，或只限非商业、研究、教学用途，不列入公开 Demo 发布包。

### 1.1 地质：地质图、地层与岩石

| 名称 | 类型 | URL | 许可：商用 / 再分发 | 获取方式 | 离线 / 项目建议 |
|---|---|---|---|---|---|
| OneGeology | 全球地质图服务目录，各供数机构发布图层 | [项目](https://onegeology.org/) · [门户](https://portal.onegeology.org/) | **逐图层判断**；门户开放或支持 WMS 不代表商用、复制或再分发获准 | 查图层元数据及供数方条款；按许可使用 WMS 或下载原始数据 | 在线浏览；只有明确许可的下载件才可离线入库。🟨 |
| GLiM：Global Lithological Map | 全球岩性；所链记录为 **0.5° 网格版**，不是精细野外制图数据 | [PANGAEA 数据记录](https://doi.org/10.1594/PANGAEA.788537) | 按**该文件版本**的许可核验；若记录明确为 CC BY，则可商用、可再分发，须署名。不从论文或网格版推定其他版本许可 | 从 DOI 记录下载，保存引用信息和许可快照 | 可离线；核验后再入库。🟨 |
| USGS National Geologic Map Database | 美国地质图、地层及相关地图目录 | [NGMDB](https://ngmdb.usgs.gov/) · [USGS 版权政策](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits) | 明确由 USGS 联邦政府雇员履职制作、且没有第三方权利声明的作品：通常可商用、可再分发。州机构、合作方和第三方图件另查 | 按图幅查出版页、作者、版权与附件；下载 GeoTIFF、GIS 包或 PDF（视产品而定） | 可离线；已核实的公有领域图幅 ✅，目录内其他图幅 🟨 |
| BGS OpenGeoscience | 英国地质图、岩性及地层数据 | [OpenGeoscience](https://www.bgs.ac.uk/geological-data/opengeoscience/) · [OGL 3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/) | 明确标记 **OGL 3.0** 的产品可商用、可再分发，须按产品要求署名；不覆盖第三方材料或另有条款的数据 | 从产品页选开放下载件，保存版本及署名声明 | 可离线；明确标注 OGL 的产品 ✅，仅在线浏览的图层不自动纳入 |
| 中国地质调查局相关公开资料 / 全国地质资料馆 | 中国区域地质、地层、图幅、报告目录 | [中国地质调查局](https://www.cgs.gov.cn/) · [全国地质资料馆](https://www.ngac.org.cn/) | **公开查询、浏览或下载不等于允许商用和再分发**；逐资料核验权利说明 | 按资料编号找发布单位、下载说明及许可 | 许可明确才入库；否则只链接，内部测试也须符合条款。🟨 |
| USGS 地质科普 | 岩石、地质过程等 RAG 参考 | [What are igneous rocks?](https://www.usgs.gov/faqs/what-are-igneous-rocks) · [版权政策](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits) | USGS 自制且无第三方权利限制的正文通常为美国公有领域；图片、插图及转载内容单独核验 | 链接原文；优先用原创中文综述，不打包网页或图片 | 原创综述可离线。✅ |

### 1.2 地图底图

| 名称 | 类型 | URL | 许可：商用 / 再分发 | 获取方式 | 离线 / 项目建议 |
|---|---|---|---|---|---|
| Natural Earth | 全球行政区划、海岸线、水系等制图用底图 | [下载](https://www.naturalearthdata.com/downloads/) · [使用条款](https://www.naturalearthdata.com/about/terms-of-use/) | **公有领域**；可商用、可再分发，建议保留来源 | 下载矢量或栅格；裁剪后可转 GeoJSON、GeoPackage 等 | 可离线。适合首版 Demo；不适合步道级定位。✅ |
| OpenStreetMap 原始数据 / Geofabrik 区域提取 | 道路、步道、地名等矢量数据 | [OSM 版权](https://www.openstreetmap.org/copyright) · [Geofabrik 下载](https://download.geofabrik.de/) | **ODbL 1.0**；可商用、可再分发，须署名。公开使用或分发衍生数据库时，按 ODbL 履行适用的同许可及数据库提供义务 | 下载区域 `.osm.pbf`，按范围和标签提取 | 可离线。建议将 OSM 数据与代码及其他许可的数据分目录发布。✅ |
| OSM 标准���格瓦片 | 公共在线底图服务 | [瓦片使用政策](https://operations.osmfoundation.org/policies/tiles/) | 数据开放不等于瓦片服务无限制；按政策署名、正常缓存，**不得批量抓取或为离线使用预取瓦片** | 在线按需请求；生产应用须评估流量和服务限制 | 不作为离线包来源，不提交缓存。🌐 |
| 自建开放底图瓦片 | 可在线部署或离线打包的栅格／矢量瓦片 | [MapLibre](https://maplibre.org/) · [PMTiles](https://docs.protomaps.com/pmtiles/) | 商用、再分发取决于**输入数据、样式、字体和图标**各自的许可；软件开源不替代数据授权 | 用 Natural Earth 或合规 OSM 提取件自行制瓦片，输出 PMTiles 等 | 可离线；全部输入许可核验后可入库。✅ |

### 1.3 高程与地形（DEM）

| 名称 | 类型 | URL | 许可：商用 / 再分发 | 获取方式 | 离线 / 项目建议 |
|---|---|---|---|---|---|
| NASA SRTMGL1 v003 | 约 30 m（1 角秒）高程栅格；非全球无缝覆盖 | [产品与下载](https://doi.org/10.5067/MEaSUREs/SRTM/SRTMGL1.003) | 该 NASA 公开产品可商用、可再分发；保留产品引用。不要把这项结论套用到第三方重新打包的 SRTM 产品 | 通过 Earthdata 按范围下载，可能需要免费账号；裁剪成小 GeoTIFF | 可离线。适合做坡度、剖面和等高线导入测试。✅ |
| Copernicus DEM GLO-30 / GLO-90 | 全球数字表面模型（DSM），约 30 m / 90 m | [产品与许可入口](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM) | 公开的 **GLO-30 / GLO-90** 许可允许商用、再分发；按随产品发布的许可保留指定声明，并遵守原始、修改或衍生产品对应条款。不外推到 EEA-10 | 从 Copernicus Data Space 获取指定产品，记录版本并保存许可文本 | 可离线；附声明后可入库。DSM 不宜当作裸地高程。✅ |
| ASTER GDEM V003 | 约 30 m 全球高程产品 | [产品与下载](https://doi.org/10.5067/ASTER/ASTGTM.003) | 免费下载不作为商用或镜像分发的依据；发布前核对该版本适用的数据使用条款和 METI/NASA 署名要求 | 按产品页通过 Earthdata 获取，记录版本和条款 | 可离线处理；未核验前不入公开仓库，内部测试也须符合条款。🟨 |

### 1.4 路线、轨迹与站点

| 名称 | 类型 | URL | 许可：商用 / 再分发 | 获取方式 | 离线 / 项目建议 |
|---|---|---|---|---|---|
| OSM trails / 徒步路线关系 | 真实地图要素，如 `highway=path`、`route=hiking`；不是实测 GPS 轨迹 | [区域提取](https://download.geofabrik.de/) · [OSM 版权](https://www.openstreetmap.org/copyright) | **ODbL 1.0**；可商用、可再分发，须署名并履行适用义务。导出为 GPX/KML 不会消除这些义务 | 从区域 PBF 提取步道或路线关系，转为 GPX/KML/GeoJSON；保留要素 ID 和提取日期 | 可离线。适合测试真实路线拓扑，不代表通行权或开放状态。✅ |
| US Forest Service：National Forest System Trails | 美国国家森林系统步道矢量 | [USFS Enterprise Data Warehouse](https://data.fs.usda.gov/geodata/edw/datasets.php) | 确认为联邦政府制作且无第三方限制的发布件可商用、可再分发；合编图层看具体元数据 | 在目录定位步道产品，下载 GIS 数据并转换为 KML/GPX | 可离线；核验具体发布件后使用。🟨 |
| Wikimedia Commons 上明确许可的 GPX/KML 等路线文件 | 社区上传的路线或轨迹，格式与覆盖不固定 | [文件检索](https://commons.wikimedia.org/wiki/Special:MediaSearch) · [再利用指引](https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia) | 逐文件确认。**CC0、CC BY、CC BY-SA** 允许商用和再分发；按版本履行署名及适用的相同方式共享义务 | 下载原始文件，保存文件页链接、作者和许可版本；检查是否包含个人起终点 | 可离线；只提交权���来源清楚的文件。🟨 |

## 2. 可直接导入的 Demo 文件

### `demo-data/rag/igneous-rocks-zh.md`

这是依据 USGS 科普资料撰写的**原创中文综述**，不是官方译文，也未搬运原文或插图。正文四段可直接按空行切分为 RAG 文档块；将文件头的来源字段继承到每个块。

```markdown
---
title: "野外常见火成岩：花岗岩、玄武岩与识别线索"
content_type: "original_summary"
source_title: "USGS — What are igneous rocks?"
source_url: "https://www.usgs.gov/faqs/what-are-igneous-rocks"
source_role: "火成岩的形成与分类参考；观察流程为原创教学说明"
---

火成岩由熔融岩石冷却、凝固形成。熔融物留在地下时称为岩浆，喷出地表后称为熔岩。地下岩浆通常冷却较慢，矿物晶体有较多时间长大；地表熔岩往往冷却较快，形成细粒结构，有时甚至形成玻璃质。野外可以先记录晶粒是否肉眼可见、不同晶粒的大小差异，再把冷却环境作为解释，而不是把解释当成已经观察到的事实。

花岗岩是常见的侵入岩，通常可以看到相互嵌合的矿物颗粒，主要组分包括石英和长石，也可能见到云母等深色矿物。观察时宜优先看已有的新鲜断面，因为风化表皮可能发黄、发红，遮盖��有色泽和颗粒边界。只凭颜色浅、颗粒粗，不能把露头确定为花岗岩；矿物比例看不清时，可先记录为“浅色粗粒岩，初判为花岗质，待复核”。

玄武岩是常见的喷出岩，往往呈深灰至黑色，基质较细，但也可能含有肉眼可见的较大晶体。部分熔岩凝固时保留气泡形成的气孔，另一些样品则很致密，所以有无气孔都不能单独决定岩名。记录时可分别描述基质、较大晶体和孔洞，并留意表层褐色是否来自风化。无法看清矿物组成时，“深色细粒岩”比直接定名更便于复核。

整理露头记录时，可把证据分为三层：第一层是可直接复查的观察，例如颜色、粒度和颗粒接触；第二层是依据这些现象提出的暂定岩名；第三层是下一步需要核对的证据，例如区域地质图或已有薄片描述。同一块滚落岩石未必代表脚下的基岩，记录中应区分原位露头与松散块体。拍照时附比例尺，并注明照片对应的是风化面还是已有断面。
```

### `demo-data/routes/yosemite-valley-schematic.kml`

地点真实，坐标为近似值，连线手工构造。来源索引：[美国国家公园管理局（NPS）— Yosemite 地图](https://www.nps.gov/yose/planyourvisit/maps.htm)。未复制官方地图、路线或���迹。KML 坐标采用 WGS 84，经度在前、纬度在后。

```xml
<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>优胜美地山谷站点连线 — 示意，非精确坐标</name>
    <description>公共地点名称参考 NPS Yosemite 地图。站点坐标为人工近似值，连线为合成测试几何，不代表道路、步道、实测轨迹或通行建议，不用于导航。</description>
    <ExtendedData>
      <Data name="data_kind"><value>schematic_route</value></Data>
      <Data name="coordinate_quality"><value>approximate</value></Data>
      <Data name="source_role"><value>place_name_reference_only</value></Data>
      <Data name="source_url"><value>https://www.nps.gov/yose/planyourvisit/maps.htm</value></Data>
      <Data name="not_for_navigation"><value>true</value></Data>
    </ExtendedData>

    <Style id="demo-line">
      <LineStyle>
        <color>ff00a5ff</color>
        <width>4</width>
      </LineStyle>
    </Style>

    <Placemark>
      <name>示意连线：Tunnel View → Bridalveil Fall → El Capitan Meadow</name>
      <description>示意，非精确坐标；仅测试 LineString 导入，不沿实际道路线形。</description>
      <styleUrl>#demo-line</styleUrl>
      <LineString>
        <tessellate>1</tessellate>
        <altitudeMode>clampToGround</altitudeMode>
        <coordinates>
          -119.6770,37.7156,0
          -119.6630,37.7160,0
          -119.6500,37.7168,0
          -119.6410,37.7200,0
          -119.6320,37.7240,0
        </coordinates>
      </LineString>
    </Placemark>

    <Placemark>
      <name>S01 — Tunnel View</name>
      <description>真实地点；示意，非精确坐标。</description>
      <Point><coordinates>-119.6770,37.7156,0</coordinates></Point>
    </Placemark>

    <Placemark>
      <name>S02 — Bridalveil Fall Trailhead</name>
      <description>真实地点；点位表示步道入口附近，不是瀑布位置。示意，非精确坐标。</description>
      <Point><coordinates>-119.6500,37.7168,0</coordinates></Point>
    </Placemark>

    <Placemark>
      <name>S03 — El Capitan Meadow</name>
      <description>真实地点；点位不代表入口或停车位。示意，非精确坐标。</description>
      <Point><coordinates>-119.6320,37.7240,0</coordinates></Point>
    </Placemark>
  </Document>
</kml>
```

**导入验收：** RAG 索引应得到 4 个正文块，每块带 USGS 来源链接；KML 应得到 **1 条线、3 个点**，线包含 5 个顶点。坐标第三项 `0` 是示例值，不是实测高程。

## 3. 数据标注与 GitHub 发布

| ���件或数据 | 哪部分是真实的 | 导入后怎么标 |
|---|---|---|
| `igneous-rocks-zh.md` | 地质事实参考真实的 USGS 资料；中文表述与野外记录示例为原创，不是实地观测日志 | `data_kind=original_summary`；RAG 引用显示“原创中文综述｜事实参考：USGS”，不标作“USGS 原文” |
| `yosemite-valley-schematic.kml` | 地名及地点真实；坐标近似，连线合成，无官方 GPS 轨迹 | `data_kind=schematic_route`、`coordinate_quality=approximate`、`not_for_navigation=true`；在地图图层名和弹窗均显示“示意，非精确坐标” |
| 后续下载的 Natural Earth、SRTM、OSM 等 | 真实公开数据；裁剪、重投影或格式转换后属于处理件，不是合成数据 | `data_kind=public_dataset`；记录产品版本、上游地址、许可、署名、处理步骤；在地图界面按许可显示署名 |

在 `demo-data/SOURCES.md` 为每个入库文件记录：**仓库路径、数据性质、上游产品和版本、来源 URL、获取日期、许可及链接、规定署名、裁剪或转换步骤**。原创 Demo 素材可由项目维护者在有权授权的范围内单独以 CC0 发布；第三方数据保留各自条款，不随仓库代码许可证重新授权。