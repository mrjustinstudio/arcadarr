#!/usr/bin/env bash
# Start a throwaway copy of Arcadarr for the quality checks that need one
# running (.github/workflows/quality.yml), from the image the image job built.
#
#   .github/scripts/start_copy.sh [--no-people]
#
# 1. Loads the image (arcadarr-image.tar.gz in the working folder).
# 2. Shuts the copy in: anything it starts toward the internet is refused, so
#    nothing a check makes it do can reach IGDB, Prowlarr or anyone else. It
#    can still answer this runner. A test connection proves the wall is up.
# 3. Starts it on http://127.0.0.1:6502 with an empty data folder, as this
#    runner's user (PUID/PGID), and waits for it.
#    The rate limit is off: the route checks and the fuzzer send hundreds of
#    requests a minute, and the limit has its own tests.
# 4. Adds made-up games (ci_seed.py).
# 5. Unless --no-people: makes ci-admin and ci-member (ci_people.py). With
#    --no-people nobody is made, for a check that makes the first admin the
#    way a person does, on the first-run page.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
url="http://127.0.0.1:6502"
data="${RUNNER_TEMP:-/tmp}/arcadarr-data"

docker load --input arcadarr-image.tar.gz
mkdir -p "$data"

subnet="$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Subnet}}')"
sudo iptables -I DOCKER-USER -s "$subnet" ! -d "$subnet" -m conntrack --ctstate NEW -j REJECT
echo "The copy's network ($subnet) can't start connections outside itself"

# unless-stopped, as in our compose file: in a container, Restart (in the
# account menu, which ZAP's crawler can click) ends the process normally and
# leaves starting it again to the restart policy.
docker run --detach --name arcadarr --restart unless-stopped \
  --publish 127.0.0.1:6502:6502 \
  --env PUID="$(id -u)" --env PGID="$(id -g)" \
  --env ARCADARR_DISABLE_RATE_LIMIT=1 \
  --volume "$data:/data" \
  --volume "$here:/ci:ro" \
  arcadarr-ci:test

for _ in $(seq 1 90); do
  if curl --silent --fail "$url/api/system/health" > /dev/null; then break; fi
  sleep 1
done
if ! curl --silent --fail "$url/api/system/health"; then
  docker logs arcadarr
  exit 1
fi
echo

if docker exec arcadarr python -c "import socket; socket.create_connection(('1.1.1.1', 443), timeout=5)" 2> /dev/null; then
  echo "The copy reached the internet: the wall isn't up" >&2
  exit 1
fi
echo "Checked: the copy can't reach the internet"

docker exec --user "$(id -u):$(id -g)" arcadarr python /ci/ci_seed.py

echo "ARCADARR_URL=$url" >> "${GITHUB_ENV:-/dev/null}"
if [ "${1:-}" != "--no-people" ]; then
  ARCADARR_URL="$url" python3 "$here/ci_people.py"
fi
