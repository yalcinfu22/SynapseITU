#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../../.."
usage() {
  echo "Usage: $0 [--rollback REVISION | --backup PATH]" >&2
  exit 2
}

rollback=""
input_backup=""
if [[ $# -gt 0 ]]; then
  [[ $# == 2 && -n "$2" ]] || usage
  case "$1" in
    --rollback) rollback="$2" ;;
    --backup) input_backup="$2"; [[ -f "$input_backup" && -r "$input_backup" ]] || usage ;;
    *) usage ;;
  esac
fi

scratch=$(mktemp -d)
suffix=$(python -c 'from uuid import uuid4; print(uuid4().hex)')
source_db="synapseitu_backup_src_$suffix"
restore_db="synapseitu_backup_dst_$suffix"
# PostgreSQL names must stay within 63 bytes.
[[ ${#source_db} -le 63 && ${#restore_db} -le 63 ]]
source_created=0
restore_created=0

postgres() {
  docker compose exec -T db sh -c 'exec "$0" -U "$POSTGRES_USER" "$@"' "$@"
}

cleanup() {
  if [[ "$restore_created" == 1 ]]; then
    postgres dropdb --if-exists --force "$restore_db" || true
  fi
  if [[ "$source_created" == 1 ]]; then
    postgres dropdb --if-exists --force "$source_db" || true
  fi
  rm -f "$scratch/backup.dump"
  rmdir "$scratch"
}
trap cleanup EXIT

migrate() {
  docker compose run --rm -T --no-deps -e "POSTGRES_DB=$source_db" migrate "$@"
}

query() {
  local database=$1
  shift
  postgres psql -XqAt -v ON_ERROR_STOP=1 -d "$database" "$@"
}

head_output=$(migrate heads)
expected_head=$(awk '/\(head\)/ {print $1}' <<<"$head_output")
[[ "$expected_head" =~ ^[a-zA-Z0-9_]+$ ]] || { echo 'Expected one Alembic head' >&2; exit 1; }

if [[ -z "$input_backup" ]]; then
  postgres createdb -T template0 "$source_db"
  source_created=1
  migrate upgrade head
  query "$source_db" <<'SQL'
INSERT INTO institutions (id, name)
VALUES ('00000000-0000-0000-0000-000000000001', 'Backup restore fixture');
SQL
  if [[ -n "$rollback" ]]; then
    [[ "$rollback" != "$expected_head" && "$rollback" =~ ^[a-zA-Z0-9_]+$ ]] || usage
    migrate downgrade "$rollback"
    [[ "$(query "$source_db" -c 'SELECT version_num FROM alembic_version')" == "$rollback" ]]
    migrate upgrade head
  fi
  input_backup="$scratch/backup.dump"
  postgres pg_dump -Fc --no-owner --no-privileges -d "$source_db" > "$input_backup"
fi

postgres createdb -T template0 "$restore_db"
restore_created=1
postgres pg_restore --exit-on-error --no-owner --no-privileges -d "$restore_db" < "$input_backup"
[[ "$(query "$restore_db" -c 'SELECT version_num FROM alembic_version')" == "$expected_head" ]]
[[ "$(query "$restore_db" -c "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")" == t ]]
[[ "$(query "$restore_db" -c 'SELECT count(*) FROM institutions')" =~ ^[0-9]+$ ]]
if [[ "$source_created" == 1 ]]; then
  [[ "$(query "$restore_db" -c 'SELECT name FROM institutions')" == 'Backup restore fixture' ]]
fi
printf 'PASS: restored a separate PostgreSQL database at Alembic head %s with pgvector\n' "$expected_head"
