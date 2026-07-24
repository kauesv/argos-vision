FROM python:3.14.6

WORKDIR /bot/app

# Install system dependencies
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        gcc \
        tzdata && \
    # limpar o cache do apt.
    rm -rf /var/lib/apt/lists/*

# Configura o fuso horário
RUN ln -snf /usr/share/zoneinfo/America/Sao_Paulo /etc/localtime && \
    echo "America/Sao_Paulo" > /etc/timezone

COPY requirements.txt /bot/app/requirements.txt

# Install Python dependencies
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r /bot/app/requirements.txt

COPY . /bot/app

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Default command
CMD ["python", "app.py"]
