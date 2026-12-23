FROM python:3.13-slim
WORKDIR /conector
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY conector.py bancos.py ./
# so dentro do Docker: quem limita ao proprio servidor e o "ports" do compose
ENV ESCUTAR=0.0.0.0
USER nobody
CMD ["python", "-u", "conector.py"]
