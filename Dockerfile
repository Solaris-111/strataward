# StrataWard 后端镜像（演示 / 部署用）
#
# 构建：docker build -t strataward-backend .
# 运行：docker run -d --name strataward -p 8000:8000 \
#         -v strataward-data:/srv/strataward/demo/data strataward-backend
# 说明：数据库与上传原件归档都在 /srv/strataward/demo/data，务必挂载持久卷。
#       前端 web/dist 可由 Nginx 托管（见 deploy/nginx.conf），本镜像只提供后端与过渡页。
#       可选 EPSG 坐标转换依赖 pyproj：构建时加 `--build-arg EXTRA_REQUIREMENTS=pyproj`。

FROM python:3.13-slim

ARG EXTRA_REQUIREMENTS=""
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /srv/strataward

COPY demo/requirements.txt demo/requirements.txt
RUN python -m pip install --no-cache-dir -r demo/requirements.txt \
    && if [ -n "$EXTRA_REQUIREMENTS" ]; then python -m pip install --no-cache-dir $EXTRA_REQUIREMENTS; fi

COPY demo/ demo/

RUN useradd --create-home --uid 10001 strataward \
    && mkdir -p /srv/strataward/demo/data \
    && chown -R strataward:strataward /srv/strataward/demo/data
USER strataward

VOLUME ["/srv/strataward/demo/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/state', timeout=2)"

CMD ["python", "-m", "uvicorn", "demo.app:app", "--host", "0.0.0.0", "--port", "8000"]
