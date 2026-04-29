# 文辞AI — 启动与部署说明书

## 项目结构

```
wenciai/
├── frontend/                # 前端静态文件
│   ├── index.html           # 主页面
│   ├── css/style.css        # 样式
│   ├── js/main.js           # 主逻辑
│   └── assets/              # 静态资源
│
├── backend/                 # Flask API 后端
│   ├── app.py               # 主应用（24个API路由，端口5002）
│   ├── wsgi.py              # WSGI入口
│   ├── requirements.txt     # Python依赖
│   ├── venv/                # 虚拟环境
│   ├── services/            # 业务模块
│   │   ├── adapter/         # 改编适配器（LLM提取+钩子匹配）
│   │   ├── splitter/        # 小说拆解引擎
│   │   └── writer/          # 小说生成器
│   └── data/                # 数据文件
│
├── novel-rewrite-engine/    # 第三部分 AI 重写引擎（独立合入模块）
│   ├── config/              # 配置
│   ├── data/                # 最小样例数据
│   ├── docs/                # 第三部分设计文档
│   ├── generators/          # 生成主链与 RAG
│   ├── scorer/              # 评分器
│   └── scripts/             # 启动脚本
│
├── deploy/nginx.conf        # Nginx配置模板
├── wsgi.py                  # 根目录部署入口
├── gunicorn_conf.py         # Gunicorn配置
└── .env                     # 环境变量（API密钥等）
```

### 第三部分说明

`novel-rewrite-engine/` 是本次新增的第三部分模块，当前先以独立引擎方式合入，避免直接覆盖现有 `backend/services/writer` 和 `novel-writing` 目录。

后续如果要和主站后端打通，建议由 `backend` 新增调用层，而不是直接把第三部分代码塞进旧 writer 模块。

---

## 一、本地开发启动

### 1. 启动后端

```bash
cd /Users/yiye/Desktop/文辞/wenciai/backend
source venv/bin/activate
python app.py
```

后端将运行在 `http://127.0.0.1:5002`。

### 2. 打开前端

直接用浏览器打开前端页面：

```bash
open /Users/yiye/Desktop/文辞/wenciai/frontend/index.html
```

或在浏览器地址栏输入：
```
file:///Users/yiye/Desktop/文辞/wenciai/frontend/index.html
```

### 3. 停止后端

```bash
lsof -ti:5002 | xargs kill -9
```

### 4. 后台运行后端（不占用终端）

```bash
cd /Users/yiye/Desktop/文辞/wenciai/backend
source venv/bin/activate
nohup python app.py > /tmp/wenciai_backend.log 2>&1 &
```

查看日志：
```bash
tail -f /tmp/wenciai_backend.log
```

---

## 二、前端 API 地址切换

前端 `frontend/js/main.js` 第 6 行：

```javascript
const API_BASE = 'http://localhost:5002';  // 本地开发
// const API_BASE = '';                    // 生产环境（Nginx同域代理）
```

- **本地开发**：设为 `'http://localhost:5002'`
- **生产部署**：设为 `''`（空字符串，由 Nginx 反向代理）

---

## 三、宝塔面板生产部署

### 1. 上传代码

将整个 `wenciai/` 目录上传到服务器，例如 `/www/wwwroot/wenciai/`

### 2. 服务器安装依赖

```bash
cd /www/wwwroot/wenciai/backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. 配置环境变量

编辑 `/www/wwwroot/wenciai/.env`，确保 API 密钥正确：

```env
ARK_API_KEY=你的火山引擎API密钥
ARK_BASE_URL=https://ark.cn-beijing.volces.com/api/v3
ARK_MODEL=deepseek-v3-250324
```

### 4. 修改前端 API 地址

将 `frontend/js/main.js` 第 6 行改为：

```javascript
const API_BASE = '';
```

### 5. 配置 Nginx

在宝塔面板的网站 Nginx 配置中添加（参考 `deploy/nginx.conf`）：

```nginx
server {
    listen 80;
    server_name 你的域名;

    # 前端静态文件
    location / {
        root /www/wwwroot/wenciai/frontend;
        index index.html;
        try_files $uri $uri/ /index.html;
    }

    # API 反向代理到后端
    location /api/ {
        proxy_pass http://127.0.0.1:5002;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_read_timeout 300s;
        proxy_send_timeout 300s;
    }
}
```

### 6. 启动后端（Gunicorn）

```bash
cd /www/wwwroot/wenciai
source backend/venv/bin/activate
gunicorn -c gunicorn_conf.py wsgi:app
```

或使用宝塔的 Python 项目管理器：
- 项目路径：`/www/wwwroot/wenciai`
- 启动命令：`gunicorn -c gunicorn_conf.py wsgi:app`
- Python 版本：选择 3.9+

---

## 四、常用命令速查

| 操作 | 命令 |
|------|------|
| 本地启动后端 | `cd backend && source venv/bin/activate && python app.py` |
| 本地打开前端 | `open frontend/index.html` |
| 停止后端 | `lsof -ti:5002 \| xargs kill -9` |
| 查看后端日志 | `tail -f /tmp/wenciai_backend.log` |
| 测试API是否正常 | `curl http://127.0.0.1:5002/api/workflow/metadata` |
| 安装新依赖 | `cd backend && source venv/bin/activate && pip install 包名` |
| 生产启动(Gunicorn) | `gunicorn -c gunicorn_conf.py wsgi:app` |

---

## 五、注意事项

1. **首次使用**需确保 `.env` 文件中的 API 密钥已正确配置
2. 后端端口固定为 **5002**，如需修改请同时修改 `backend/app.py`、`gunicorn_conf.py` 和 Nginx 配置
3. 本地开发时，前端通过 `file://` 协议打开，CSS/JS 使用相对路径
4. 生产环境前端由 Nginx 托管，API 通过 `/api/` 路径反向代理到后端
5. 长时间 AI 生成任务（如逐章写作）的超时时间已设为 300 秒
