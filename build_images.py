"""Clone the models and build their Docker images with the host network.

floatCSEP builds images on the default bridge network; on hosts where that network has no DNS
(pansito) pip cannot reach PyPI and the build fails. This builds each missing image with
`docker build --network host`, under the tag and label floatCSEP looks for, so `floatcsep run`
finds it and skips the build.

usage: python build_images.py [config.yml]
"""
import os
import subprocess
import sys

from floatcsep.experiment import Experiment

cfg = sys.argv[1] if len(sys.argv) > 1 else "config.yml"

# clone pass, then reload so the source hashes are computed on the cloned folders
for m in Experiment.from_yml(cfg, logging=False).models:
    if m.giturl and not (m.registry.path.is_dir() and any(m.registry.path.iterdir())):
        os.makedirs(m.registry.dir, exist_ok=True)
        m.get_source(m.zenodo_id, m.giturl, branch=m.repo_hash)

for m in Experiment.from_yml(cfg, logging=False).models:
    env = getattr(m, "environment", None)
    if env is None or not hasattr(env, "image_tag"):
        continue
    if env.env_exists():
        print(f"{m.name}: {env.image_tag} exists")
        continue
    print(f"{m.name}: building {env.image_tag}")
    subprocess.run(
        [
            "docker", "build", "--network", "host", "-t", env.image_tag,
            "--label", f"{env.HASH_LABEL}={env.build_hash}",
            "--build-arg", f"USER_UID={os.getuid()}", "--build-arg", f"USER_GID={os.getgid()}",
            os.path.abspath(env.model_directory),
        ],
        check=True,
    )
