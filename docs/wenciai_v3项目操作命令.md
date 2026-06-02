# wenciai_v3 项目操作命令

适用环境：

- 服务器项目目录：`/www/wwwroot/wenciai_v3`
- Gunicorn 配置文件：`/www/wwwroot/wenciai_v3/gunicorn_conf.py`
- Python 虚拟环境：`/www/wwwroot/wenciai_v3/backend/venv`
- 服务端口：`5002`

更新日期：2026-06-01

本文档分两层：

1. 日常部署优先使用 `deploy_bt.sh`。
2. 手动 Gunicorn 命令只用于排障和兜底。

---

## 零、日常最短路径

线上部署：

```bash
cd /www/wwwroot/wenciai_v3
git pull --ff-only origin main
bash deploy_bt.sh
```

RAG / corpus_100 重建：

```bash
cd /www/wwwroot/wenciai_v3
bash rebuild_rag.sh
```

健康检查：

```bash
curl -fsS http://127.0.0.1:5002/api/workflow/metadata
curl -i 'http://127.0.0.1:5002/api/tasks?user_id=223&nickname=小软'
```

日志：

```bash
tail -f /www/wwwlogs/python/wenciai_v3/gunicorn_error.log
```

如果 `deploy_bt.sh` 已经成功，不需要再手动执行后面的 Gunicorn 启停命令。

---

本文档手动命令部分的目标只有一个：

`以后只保留这一套 Gunicorn 控制方式，不再混用宝塔启动、手动 nohup、旧版 wenciai_v2 命令。`

---

## 一、手动 Gunicorn 唯一标准

统一使用下面这个 Gunicorn 启动入口：

```bash
cd /www/wwwroot/wenciai_v3
/www/wwwroot/wenciai_v3/backend/venv/bin/gunicorn -c /www/wwwroot/wenciai_v3/gunicorn_conf.py -D wsgi:app
```

说明：

- `-c /www/wwwroot/wenciai_v3/gunicorn_conf.py`：强制使用当前项目的正式配置
- `-D`：后台守护启动
- `wsgi:app`：从项目根目录的 `wsgi.py` 加载 Flask 应用

---

## 二、启动命令

仅在服务当前未运行时使用：

```bash
cd /www/wwwroot/wenciai_v3
rm -f /www/wwwroot/wenciai_v3/gunicorn.pid
/www/wwwroot/wenciai_v3/backend/venv/bin/gunicorn -c /www/wwwroot/wenciai_v3/gunicorn_conf.py -D wsgi:app
```

启动后检查：

```bash
cat /www/wwwroot/wenciai_v3/gunicorn.pid
lsof -i :5002
curl -I http://127.0.0.1:5002/
```

---

## 三、停止命令

优先按 `pidfile` 正常停止：

```bash
if [ -f /www/wwwroot/wenciai_v3/gunicorn.pid ]; then
  kill -TERM "$(cat /www/wwwroot/wenciai_v3/gunicorn.pid)"
  sleep 3
fi
```

如果进程没有退出，再强制清理：

```bash
if [ -f /www/wwwroot/wenciai_v3/gunicorn.pid ] && kill -0 "$(cat /www/wwwroot/wenciai_v3/gunicorn.pid)" 2>/dev/null; then
  kill -9 "$(cat /www/wwwroot/wenciai_v3/gunicorn.pid)"
fi

lsof -ti:5002 | xargs kill -9 2>/dev/null
rm -f /www/wwwroot/wenciai_v3/gunicorn.pid
```

---

## 四、重启命令

推荐始终使用这一组完整重启命令：

```bash
cd /www/wwwroot/wenciai_v3

if [ -f /www/wwwroot/wenciai_v3/gunicorn.pid ]; then
  kill -TERM "$(cat /www/wwwroot/wenciai_v3/gunicorn.pid)"
  sleep 3
fi

if [ -f /www/wwwroot/wenciai_v3/gunicorn.pid ] && kill -0 "$(cat /www/wwwroot/wenciai_v3/gunicorn.pid)" 2>/dev/null; then
  kill -9 "$(cat /www/wwwroot/wenciai_v3/gunicorn.pid)"
fi

lsof -ti:5002 | xargs kill -9 2>/dev/null
rm -f /www/wwwroot/wenciai_v3/gunicorn.pid

/www/wwwroot/wenciai_v3/backend/venv/bin/gunicorn -c /www/wwwroot/wenciai_v3/gunicorn_conf.py -D wsgi:app

cat /www/wwwroot/wenciai_v3/gunicorn.pid
curl -I http://127.0.0.1:5002/
```

---

## 五、状态检查命令

检查 Gunicorn 进程：

```bash
ps -ef | grep gunicorn | grep wsgi:app
```

检查 5002 端口：

```bash
lsof -i :5002
```

检查本机健康状态：

```bash
curl -I http://127.0.0.1:5002/
curl -I https://wenci.tianzhi8888.com
```

---

## 六、日志位置

Gunicorn 访问日志：

```bash
/www/wwwlogs/python/wenciai_v3/gunicorn_access.log
```

Gunicorn 错误日志：

```bash
/www/wwwlogs/python/wenciai_v3/gunicorn_error.log
```

实时查看：

```bash
tail -f /www/wwwlogs/python/wenciai_v3/gunicorn_error.log
tail -f /www/wwwlogs/python/wenciai_v3/gunicorn_access.log
```

---

## 七、明确禁止的做法

为了避免再次出现 “5002 已被占用”，以后不要再混用下面这些方式：

1. 不要一边用宝塔 Python 项目“启动”，一边手动执行 Gunicorn
2. 不要再手动执行 `nohup gunicorn ...`
3. 不要再执行旧版 `wenciai_v2` 路径命令
4. 不要同时使用 `uwsgi.ini` 和 Gunicorn
5. 不要用 `python backend/app.py` 直接占用 `5002`

如果必须统一管理，请只认本文档中的这一套命令。

---

## 八、5002 被占用时的标准处理

当出现 “Address already in use” 或 “5002 被占用” 时，不要直接再启动一次。

先执行：

```bash
ps -ef | grep gunicorn | grep wsgi:app
lsof -i :5002
```

然后执行标准重启命令（见第四节），不要手工拼接其他命令。

---

## 九、一句话操作指南

日常只记这三条：

启动：

```bash
cd /www/wwwroot/wenciai_v3 && rm -f /www/wwwroot/wenciai_v3/gunicorn.pid && /www/wwwroot/wenciai_v3/backend/venv/bin/gunicorn -c /www/wwwroot/wenciai_v3/gunicorn_conf.py -D wsgi:app
```

停止：

```bash
kill -TERM "$(cat /www/wwwroot/wenciai_v3/gunicorn.pid)" && sleep 3; lsof -ti:5002 | xargs kill -9 2>/dev/null; rm -f /www/wwwroot/wenciai_v3/gunicorn.pid
```

重启：

```bash
cd /www/wwwroot/wenciai_v3 && if [ -f /www/wwwroot/wenciai_v3/gunicorn.pid ]; then kill -TERM "$(cat /www/wwwroot/wenciai_v3/gunicorn.pid)"; sleep 3; fi; lsof -ti:5002 | xargs kill -9 2>/dev/null; rm -f /www/wwwroot/wenciai_v3/gunicorn.pid; /www/wwwroot/wenciai_v3/backend/venv/bin/gunicorn -c /www/wwwroot/wenciai_v3/gunicorn_conf.py -D wsgi:app
```
