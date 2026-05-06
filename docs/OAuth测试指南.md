# 文辞AI — 看板 OAuth 登录测试指南

## 一、本地测试（OAuth 启用模式）

> 当前 `.env` 中 `OAUTH_ENABLED=true`，本地测试也启用了 OAuth 登录拦截。

### 1. 启动后端

```bash
cd backend
./venv/bin/python app.py
```

看到以下输出说明启动成功：
```
[HookMatcher] 已加载 420 个核心梗标签...
 * Running on http://127.0.0.1:5002
```

> ⚠️ 如果端口被占用，先清理：`kill -9 $(lsof -t -i :5002)`

### 2. 用 curl 测试完整登录流程

打开终端，**逐条复制粘贴**运行以下命令：

```bash
# ① 检查状态（应返回 oauth_enabled: true, logged_in: false）
curl -s http://localhost:5002/auth/status | python3 -m json.tool
```

```bash
# ② 未登录时访问 API（应被拦截，返回 401 + authorize_url）
curl -s http://localhost:5002/api/user/info | python3 -m json.tool
```

```bash
# ③ 模拟登录（开发环境允许，返回 302）
curl -s -c /tmp/cookie.txt http://localhost:5002/auth/mock_login -o /dev/null -w "HTTP状态码: %{http_code}\n"
```

```bash
# ④ 登录后检查状态（应返回 logged_in: true, userId: 999）
curl -s -b /tmp/cookie.txt http://localhost:5002/auth/status | python3 -m json.tool
```

```bash
# ⑤ 登录后访问 API（应正常返回数据，不再被拦截）
curl -s -b /tmp/cookie.txt http://localhost:5002/api/user/info | python3 -m json.tool
```

```bash
# ⑥ 退出登录（注意 -c 保存新 cookie）
curl -s -b /tmp/cookie.txt -c /tmp/cookie.txt -X POST http://localhost:5002/api/user/logout | python3 -m json.tool
```

```bash
# ⑦ 退出后访问 API（应再次被拦截 401）
curl -s -b /tmp/cookie.txt http://localhost:5002/api/user/info | python3 -m json.tool
```

### 3. 预期结果对照表

| 步骤 | 接口 | 预期结果 |
|------|------|----------|
| ① | `/auth/status` | `oauth_enabled: true`, `logged_in: false` |
| ② | `/api/user/info` | 401 + `login_required: true` + `authorize_url` |
| ③ | `/auth/mock_login` | HTTP 302（模拟登录成功） |
| ④ | `/auth/status` | `logged_in: true`, `userId: 999` |
| ⑤ | `/api/user/info` | 正常返回用户信息 |
| ⑥ | `/api/user/logout` | `已退出登录` |
| ⑦ | `/api/user/info` | 401 + `login_required: true`（再次被拦截） |

### 4. 在浏览器中测试

1. 打开前端页面：`open frontend/index.html`
2. 打开浏览器开发者工具（`Cmd+Option+I`），切到 Console
3. 页面会调用 `/auth/status`，控制台会显示 OAuth 状态
4. 尝试操作（如点击"开始拆解"），如果未登录会提示跳转登录
5. 手动访问 `http://localhost:5002/auth/mock_login` 模拟登录后再试

### 5. 如果想关闭 OAuth（纯开发模式）

修改 `.env`：
```
OAUTH_ENABLED=false
```
重启后端，所有 API 不再需要登录即可直接访问。

---

## 二、生产环境测试（服务器部署后）

### 1. 修改配置

在服务器上编辑 `.env` 文件：
```bash
# 开启 OAuth
OAUTH_ENABLED=true

# 设置一个强密码作为 Session 密钥（必须修改！）
FLASK_SECRET_KEY=你自己设定的一个随机长字符串

# 看板配置（一般不需要改）
KANBAN_BASE_URL=https://manager.tianzhi8888.com
KANBAN_CLIENT_ID=wenci
KANBAN_CLIENT_SECRET=AE9B82B813A98862200998638D98524C
KANBAN_REDIRECT_URI=http://124.174.31.51/auth/callback
```

### 2. 重启服务

```bash
# 如果用的 gunicorn
kill -HUP $(cat /tmp/gunicorn_wenciai.pid)
# 或者
supervisorctl restart wenciai
```

### 3. 测试登录流程

1. **打开网站首页**：`http://124.174.31.51/`
2. **页面正常显示**，但点击任何需要 API 的按钮时：
   - 如果未登录，会弹出提示"登录已过期，正在跳转到看板登录..."
   - 自动跳转到看板授权页面：`https://manager.tianzhi8888.com/oauth/authorize?clientId=wenci&redirectUri=...`
3. **在看板页面登录**，登录成功后会跳回：`http://124.174.31.51/auth/callback?code=xxxxx`
4. **后端用 code 换取 token**，再获取用户信息，存入 session
5. **最终跳转回首页** `http://124.174.31.51/`，右上角显示用户名

### 4. 测试退出

点击右上角的"退出"按钮，页面会自动刷新。

### 5. 用 curl 验证

```bash
# 在服务器上测试
curl -s http://localhost:5002/auth/status
# 应该返回: {"logged_in": false, "oauth_enabled": true}

# 测试未登录时 API 拦截
curl -s http://localhost:5002/api/workflow/metadata
# 应该返回: {"error": "未登录...", "login_required": true, "authorize_url": "..."}
```

---

## 三、常见问题排查

### Q1: 页面打开空白或报错
- 检查后端是否在运行：`curl http://localhost:5002/auth/status`
- 检查端口是否被占用：`lsof -i :5002`
- 如果有多个进程，先全部杀掉再重启：`kill -9 $(lsof -t -i :5002)`

### Q2: CORS 错误（跨域）
- 开发模式用 `file://` 打开 HTML 可能有 CORS 问题
- 解决方案：直接通过服务器（Nginx）访问，不用 `file://`

### Q3: 登录后又被踢出
- Flask 默认用内存 Session，重启后会失效
- Session 有效期 2 小时（可在 `app.py` 中修改 `permanent_session_lifetime`）
- 多 worker 场景需要用 Redis 做 Session 存储

### Q4: 看板回调报错
- 检查 `KANBAN_REDIRECT_URI` 是否与看板后台配置一致
- 检查服务器能否访问看板：`curl -s https://manager.tianzhi8888.com/oauth/token`
- 查看后端日志中的 `[OAuth]` 前缀信息

### Q5: 如何临时关闭登录要求
修改 `.env` 文件：
```
OAUTH_ENABLED=false
```
然后重启后端即可。
