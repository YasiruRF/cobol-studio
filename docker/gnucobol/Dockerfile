# GnuCOBOL reference oracle + sandboxed runner.
# Usage: docker run --rm --network none --memory 256m --cpus 1 -v "$PWD:/work:ro" -w /work \
#          cobolstudio/gnucobol cobc -x -free -o /tmp/p prog.cbl && /tmp/p
FROM debian:bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends gnucobol3 \
 && rm -rf /var/lib/apt/lists/*
RUN useradd -m runner
USER runner
WORKDIR /home/runner
CMD ["cobc", "--version"]
