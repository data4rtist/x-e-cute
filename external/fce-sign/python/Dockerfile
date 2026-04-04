ARG TEE_NODE_VERSION=main

FROM golang:1.25.1-alpine AS node-builder

RUN apk add --no-cache git ca-certificates tzdata
ENV GOTELEMETRY=off
ENV GOMODCACHE=/tmp/go-mod-cache
ENV GOCACHE=/tmp/go-build-cache

ARG TEE_NODE_VERSION
WORKDIR /node
RUN git clone --depth 1 --branch ${TEE_NODE_VERSION} https://github.com/flare-foundation/tee-node.git .

RUN go mod download
RUN CGO_ENABLED=0 GOOS=linux go build -o /node/server cmd/extension/main.go

FROM alpine:latest

WORKDIR /app

RUN apk add --no-cache python3 py3-pip gosu --repository=http://dl-cdn.alpinelinux.org/alpine/edge/community

RUN adduser -DH -u 1000 server && adduser -DH -u 1001 extension

COPY --from=node-builder /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/
COPY --from=node-builder /node/assets/google_confidential_space_root.crt assets/google_confidential_space_root.crt
COPY --from=node-builder /node/server ./
COPY external/fce-sign/python/requirements.txt ./extension-requirements.txt
COPY requirements.txt ./xecute-requirements.txt
RUN pip3 install --no-cache-dir --break-system-packages -r extension-requirements.txt -r xecute-requirements.txt
COPY external/fce-sign/python ./extension/
COPY src ./src

RUN mkdir -p /app/logs && chown -R extension:extension /app

ENV TZ=UTC
ENV MODE=1
ENV CONFIG_PORT=5500
ENV SIGN_PORT=8882
ENV EXTENSION_PORT=8883
ENV PYTHONPATH=/app/src:/app/extension

LABEL "tee.launch_policy.allow_env_override"="LOG_LEVEL"

EXPOSE 5500

CMD ["sh", "-c", "./server & gosu extension python3 extension/main.py"]
