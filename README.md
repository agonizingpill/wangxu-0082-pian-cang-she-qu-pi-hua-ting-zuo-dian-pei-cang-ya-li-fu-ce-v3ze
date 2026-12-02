# 偏舱 · 社区皮划艇坐垫配舱压力复测

岩湾社区借用点的 4 名器材员负责坐垫和艇座的物料台架检查。以往只登记垫宽，扣件位置和空载、带砝码的静态测图分在各人本子里，双重发放也可能冲突。本后端把物料库存、逐状态压力重建和真实取还记录连起来。所有测量为合成台架数据，不用于航行适用性判断。

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl http://127.0.0.1:18661/health
```

网关 18661、API 19661、数据库 18161。接口见 `GET /openapi.json`，用 `POST /auth/login` 带 Bearer token。主管 `admin/admin-wangxu-demo` 登艇垫和参考曲线、签借垫单。场员 `operator/operator-wangxu-demo` 登实际台试、录还件。审阅 `viewer/viewer-wangxu-demo` 查测图、重建和在借物资。

1. 08:05 核查 `KAYAK-BR7` 的座腔 380 mm、间距 154 mm。宽 428 mm 的 `PAD-BIG` 拒绝，宽 365 mm 的 `PAD-L12` 进入静态配案。
2. 固定六个测点先录空载 `TRAY-A1`。缺带载图不能跑模型。
3. 用模拟 69 kg 工况复测 `TRAY-A2`，记两组位置、真实配件是否扣合和静态偏移。项目不发设备控制指令。
4. worker 按同艇座型、是否加载分别拟合 RBF Kernel PCA，保留三轴及六点反投影，并以标准化残差对照参考分布。偏载件因为左侧异常残差较大被拦。
5. 主管复核两次扣合和台面偏移、空载与带载均通过后签垫。另一艇的替借申请不能再用同一在借实体。
6. 实物归还时登记 `BACK`，完成波次，再允许下一艇按新一份已通过的台架记录借垫。

排线松动会让空载和带载在同一个测点读偏。原判超线后，`POST /fittings/{code}/recheck/scan` 逐点试遮：两态每次遮去同一点、用原参考重训，找到唯一一个遮去后两态都达标的测点才立案收补测；找不到或不止一个都不收。立案后场员用 `POST /fittings/{code}/recheck/remeasurements` 按状态各录一份该点补测值，断线重试返回已收记录、不重复收数。两份收齐才开一单全点复判（同时提交也只开一单），复判用补测值替换疑点读数、对照原参考重训。复判两态达标且原台架见证合格才签垫。`GET /fittings/{code}` 的 `recheck` 段可查疑点、该点原读数、补测值和复判结果。

每状态 24 组六点校准图。先按各状态历史标准化，再学习低维核坐标和带正则的重建，用标准化 RMSE 及训练误差 Q90 确定阈值。实体卡要求实际留证独立于模型。

五服务为 Python 3.11/FastAPI、PostgreSQL、Redis、worker、Nginx。代码见 `backend/domain`，约束见 `backend/migrations`，种子 `backend/scripts/seed_demo.py`。状态与角色见 `001_core.sql`、`020_static_fittings.sql`、`static_maps.py`。本地安装依赖并配置数据库、Redis 和 JWT，在 `backend` 运行 `uvicorn main:app` 与 `python -m core.queue_worker`。许可证见 [LICENSE](LICENSE)。
