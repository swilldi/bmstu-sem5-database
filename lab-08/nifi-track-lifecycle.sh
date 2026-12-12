#!/usr/bin/env bash
set -euo pipefail

state=/data/flow-state
conf="$NIFI_HOME/conf"
group_id_file="$state/track-group-id"
pending_import="$state/track-import-pending"
snapshot="$state/track-flow.json"
initial_snapshot=/data/track/track-flow.json
api_url=https://localhost:8443/nifi-api

start_nifi() {
    mkdir -p "$state/archive"
    if [[ ! -e "$state/flow.json.gz" && -f "$conf/flow.json.gz" ]]; then
        cp "$conf/flow.json.gz" "$state/flow.json.gz.tmp"
        mv "$state/flow.json.gz.tmp" "$state/flow.json.gz"
    fi

    # Keep the key with the local state so encrypted controller properties can be restored.
    if [[ ! -s "$state/sensitive-props-key" ]]; then
        local key
        key=$(sed -n 's/^nifi\.sensitive\.props\.key=//p' "$conf/nifi.properties")
        if [[ -z "$key" ]]; then
            key=$(openssl rand -hex 32)
        fi
        (umask 077; printf '%s\n' "$key" > "$state/sensitive-props-key.tmp")
        mv "$state/sensitive-props-key.tmp" "$state/sensitive-props-key"
    fi
    export NIFI_SENSITIVE_PROPS_KEY
    NIFI_SENSITIVE_PROPS_KEY=$(<"$state/sensitive-props-key")

    sed -i \
        -e "s|^nifi\.flow\.configuration\.file=.*|nifi.flow.configuration.file=$state/flow.json.gz|" \
        -e "s|^nifi\.flow\.configuration\.archive\.dir=.*|nifi.flow.configuration.archive.dir=$state/archive|" \
        "$conf/nifi.properties"
    exec /opt/nifi/scripts/start.sh
}

nifi_curl() {
    # Preserve localhost for TLS SNI and use the address on which NiFi listens.
    curl --insecure --silent --show-error --max-time 15 \
        --connect-to "localhost:8443:${NIFI_WEB_HTTPS_HOST:-$HOSTNAME}:8443" "$@"
}

login() {
    token=$(nifi_curl --fail --data-urlencode "username=$SINGLE_USER_CREDENTIALS_USERNAME" \
        --data-urlencode "password=$SINGLE_USER_CREDENTIALS_PASSWORD" "$api_url/access/token")
}

api() {
    local path=$1 response
    shift
    if ! response=$(nifi_curl --fail-with-body --header "Authorization: Bearer $token" "$@" "$api_url$path"); then
        printf 'Track: request to %s failed: %s\n' "$path" "$response" >&2
        return 1
    fi
    printf '%s' "$response"
}

enable_seed_services() {
    local group_id=$1 services pool state_value
    services=$(api "/flow/process-groups/$group_id/controller-services")
    pool=$(jq -ce '.controllerServices[] | select(.component.type == "org.apache.nifi.dbcp.DBCPConnectionPool"
        and .component.name == "PostgreSQL")' <<< "$services")
    state_value=$(jq -r '.component.state' <<< "$pool")
    if [[ "$state_value" == DISABLED ]]; then
        jq -c '{revision: {version: .revision.version}, component: {id, properties: {
            Password: "${TRACK_POSTGRES_PASSWORD}"
        }}}' <<< "$pool" | api "/controller-services/$(jq -r '.id' <<< "$pool")" \
            --request PUT --header 'Content-Type: application/json' --data-binary @- > /dev/null
    fi
    jq -nc --arg id "$group_id" '{id: $id, state: "ENABLED"}' |
        api "/flow/process-groups/$group_id/controller-services" \
            --request PUT --header 'Content-Type: application/json' --data-binary @- > /dev/null
}

initialize_track() {
    local deadline=$((SECONDS + 120))
    until login 2>/dev/null; do
        if (( SECONDS >= deadline )); then
            echo "Track: NiFi API was unavailable during startup" >&2
            return 1
        fi
        sleep 2
    done
    [[ ! -s "$group_id_file" ]] || return 0

    local root group_id source_file="$initial_snapshot"
    root=$(api /flow/process-groups/root)
    group_id=$(jq -r '[.processGroupFlow.flow.processGroups[]
        | select(.component.name == "Track") | .id]
        | if length <= 1 then .[0] // empty else error("Multiple Track groups") end' <<< "$root")
    if [[ -z "$group_id" ]]; then
        touch "$pending_import"
        [[ ! -s "$snapshot" ]] || source_file="$snapshot"
        group_id=$(api "/process-groups/$(jq -er '.processGroupFlow.id' <<< "$root")/process-groups/upload" \
            --form "file=@$source_file;type=application/json" \
            --form "clientId=$(</proc/sys/kernel/random/uuid)" \
            --form 'groupName=Track' --form 'positionX=0' --form 'positionY=0' | jq -er '.id')
    fi
    if [[ -e "$pending_import" ]]; then
        enable_seed_services "$group_id"
    fi
    printf '%s\n' "$group_id" > "$group_id_file.tmp"
    mv "$group_id_file.tmp" "$group_id_file"
    rm -f "$pending_import"
    echo "Track: initialized group $group_id"
}

save_track() {
    [[ -s "$group_id_file" ]] || return 0
    login

    local group_id http_status tmp
    group_id=$(<"$group_id_file")
    tmp=$(mktemp "$state/.track-flow.XXXXXX")
    trap "rm -f -- $(printf '%q' "$tmp")" EXIT
    http_status=$(api "/process-groups/$group_id/download" \
        --no-fail-with-body --output "$tmp" --write-out '%{http_code}')
    case "$http_status" in
        200) jq -e '.flowContents.identifier != null' "$tmp" > /dev/null ;;
        404) echo "Track: group was removed; keeping the last export"; return 0 ;;
        *) echo "Track: export returned HTTP $http_status" >&2; return 1 ;;
    esac
    mv "$tmp" "$snapshot"
    trap - EXIT
    echo "Track: saved $snapshot"
}

case "${1:-}" in
    start) start_nifi ;;
    init) initialize_track ;;
    save) save_track ;;
    *) echo "Usage: $0 {start|init|save}" >&2; exit 2 ;;
esac
