FROM golang:1.24.8-alpine AS builder

ARG MINIO_VERSION=RELEASE.2025-10-15T17-29-55Z

RUN apk add --no-cache git \
    && CGO_ENABLED=0 go install -v "github.com/minio/minio@${MINIO_VERSION}" \
    && go clean -cache -modcache \
    && apk del git

FROM alpine:3.22

RUN addgroup -S -g 10001 minio \
    && adduser -S -D -u 10001 -G minio -h /home/minio minio \
    && mkdir -p /data /home/minio \
    && chown -R minio:minio /data /home/minio \
    && apk add --no-cache ca-certificates

COPY --from=builder /go/bin/minio /usr/local/bin/minio

ENV HOME=/home/minio
USER minio
VOLUME ["/data"]
EXPOSE 9000 9001

ENTRYPOINT ["minio"]
