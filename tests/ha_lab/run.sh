#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "$0")/../.." && pwd)
core=${PF_CORE_IMAGE:-sha256:af38cf2f6674a6337d1a16fd7f8ec9f27bea24152d278c341afeed2cc40f78a9}
broker_image=${PF_BROKER_IMAGE:-sha256:7b68caf9948ed56868ab9f2f1327538f3781fd6056347a014cef9709d09fad1d}
ha=
broker=
network=
fixtures=()
if [[ -n "${PF_LAB_PACKAGE:-}" ]]; then
    [[ "$PF_LAB_PACKAGE" = /* && -f "$PF_LAB_PACKAGE" ]]
    fixtures+=(--mount "type=bind,src=$PF_LAB_PACKAGE,dst=/pf-package.zip,readonly")
fi
if [[ -n "${PF_LAB_ROLLBACK:-}" ]]; then
    [[ "$PF_LAB_ROLLBACK" = /* && -f "$PF_LAB_ROLLBACK/manifest.json" ]]
    fixtures+=(--mount "type=bind,src=$PF_LAB_ROLLBACK,dst=/pf-previous,readonly")
fi
cleanup() {
    local status=$?
    if [[ -n "$broker" ]] && ! docker rm -f "$broker" >/dev/null; then
        if (( status == 0 )); then status=1; fi
    fi
    if [[ -n "$ha" ]] && ! docker rm -f "$ha" >/dev/null; then
        if (( status == 0 )); then status=1; fi
    fi
    if [[ -n "$network" ]] && ! docker network rm "$network" >/dev/null; then
        if (( status == 0 )); then status=1; fi
    fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
network=$(docker network create --internal --opt com.docker.network.bridge.gateway_mode_ipv4=isolated \
    "powerfusion-qualification-$$")
ha=$(docker run --detach --pull never --network "$network" \
    --mount "type=bind,src=$root,dst=/workspace,readonly" \
    "${fixtures[@]}" \
    --entrypoint python "$core" "/workspace/tests/ha_lab/${PF_LAB_CHECK:-check_02.py}")
broker=$(docker run --detach --pull never --network "container:$ha" \
    --entrypoint sh "$broker_image" -c \
    'printf "listener 1883 127.0.0.1\nallow_anonymous true\npersistence false\n" > /tmp/pf-broker.conf && exec mosquitto -c /tmp/pf-broker.conf')
status=$(docker wait "$ha")
docker logs "$ha"
exit "$status"
