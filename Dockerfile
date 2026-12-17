# Smart Traffic Monitor - free cloud server for Hugging Face Spaces (CPU basic)
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user PATH=/home/user/.local/bin:$PATH YOLO_CONFIG_DIR=/tmp/Ultralytics \
    PYTHONUNBUFFERED=1
WORKDIR /home/user/app

# CPU-only PyTorch keeps the image small; then the AI libraries
RUN pip install --no-cache-dir --user torch torchvision --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir --user ultralytics opencv-python-headless lap

COPY --chown=user . .
# download the AI model while building, so the first frame is fast
RUN python -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"

EXPOSE 7860
CMD ["python", "cloud_server.py", "--host", "0.0.0.0", "--port", "7860"]
