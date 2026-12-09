# GnuCOBOL reference oracle + sandboxed runner.
# The backend (edgecase/adapters.py `_SANDBOX`, I-05) runs it with: --network none --memory 256m
# --memory-swap 256m --cpus 1 --pids-limit 64 --read-only --tmpfs /tmp --cap-drop ALL
# --security-opt no-new-privileges, as the non-root `runner` user, and docker-kills it on timeout.
# Manual use: docker run --rm --network none --memory 256m --cpus 1 -v "$PWD:/work:ro" -w /work \
#          cobolstudio/gnucobol cobc -x -free -o /tmp/p prog.cbl && /tmp/p
FROM debian:bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends gnucobol3 \
 && rm -rf /var/lib/apt/lists/*
RUN useradd -m runner
USER runner
WORKDIR /home/runner
CMD ["cobc", "--version"]
