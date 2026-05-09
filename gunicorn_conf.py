# 项目根目录（从根目录启动，wsgi.py 自动添加 backend/ 到 sys.path）
chdir = '/www/wwwroot/wenciai_v3'

# 指定进程数
workers = 1

# 指定每个进程开启的线程数
threads = 2

# 启动用户
user = 'www'

# 启动模式
worker_class = 'sync'

# 绑定的ip与端口
bind = '0.0.0.0:5002'

# 设置进程文件目录（用于停止服务和重启服务，请勿删除）
pidfile = '/www/wwwroot/wenciai_v3/gunicorn.pid'

# 设置访问日志和错误信息日志路径
accesslog = '/www/wwwlogs/python/wenciai_v3/gunicorn_access.log'
errorlog = '/www/wwwlogs/python/wenciai_v3/gunicorn_error.log'

# 日志级别
loglevel = 'info'

# WSGI 入口（从项目根目录的 wsgi.py 加载）
# 启动命令：cd /www/wwwroot/wenciai_v3 && gunicorn -c gunicorn_conf.py wsgi:app
