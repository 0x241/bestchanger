FROM python:3.10

RUN apt-get update && apt-get install -y \
    jq \
    curl \
    sqlite3 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /usr/src/app

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY . .
