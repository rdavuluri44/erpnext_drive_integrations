# The support relay (README.md): one static program, nothing else. No shell, no package manager, not root.
# Build from this folder:  docker build -t support-relay:<commit> .
FROM golang:1.27.5-trixie@sha256:9e90ede802d84ae4c908cea5ebd9751386bd5c925d94e51c45b38844341e4e50 AS build
WORKDIR /src
COPY go.mod go.sum tags.txt *.go ./
ENV CGO_ENABLED=0 GOTOOLCHAIN=local GOFLAGS=-mod=readonly
RUN go build -trimpath -ldflags '-s -w' -tags "$(cat tags.txt)" -o /support-relay .

FROM scratch
COPY --from=build /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/
COPY --from=build /support-relay /support-relay
USER 65532:65532
ENV HOME=/state STATE_DIR=/state
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 CMD ["/support-relay", "healthcheck"]
ENTRYPOINT ["/support-relay"]
