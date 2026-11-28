# 衡尺盘模拟研究台（cc-quant-lab）

离线量化交易研究产品线，不接真实交易所 API。

## 技术栈

- 后端：Quart + Hypercorn（ASGI）
- 前端：`frontend/` 目录 Vue 3 CDN 单页，Hash 路由，视图模块在 `frontend/js/pages/`
- 端口：**8800**
- 登录：**admin** / **123456**（Cookie：`hengchi_session`）

## 主链

1. 装载品种与 K 线样本  
2. 登记策略参数匣  
3. 跑回测批（权益点入库）  
4. 仿真开平仓  
5. 风控尺拦截超额  
6. 盈亏日结  

## 停用策略联拒（骨签 quant-11-停用策略联拒）

- 策略停用位（`策略.状态 = 停用`）是唯一判定源；开批入口与批列表来源策略联查。
- 开批以单条 `INSERT ... SELECT` 原子读启用策集合，停用与开批同刻判定；停用策开批直接拒回，并写「回测拦截账」与风控拦截告警。
- 脏批（无开批指纹或开批时已停用）按指纹沉入「回测冷档」，现行表标记 `脏批=1`、状态置「脏批」、胜率清空；批列表照常展示但不隐藏，只标「不入统计」。
- 统计只读启用段：`/api/overview` 的 `回测批次` 只计启用段，`回测脏批` 单列；两套读数在跨表联查中同票。
- 策册、策详、开批设置、批列表与风控页均写出停用联拒因。

## 本地运行

```bash
cd backend
pip install -r requirements.txt
hypercorn app.main:app --bind 0.0.0.0:8800
```

浏览器打开 http://127.0.0.1:8800/login

## Docker

```bash
docker compose up --build
```

## 测试

```bash
cd backend
pip install -r requirements.txt
pytest ../tests -q
```