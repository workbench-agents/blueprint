import os

# What the user of the shell set for their own use of Blueprint would change what the launcher and the CLI do here.
# BLUEPRINT_LIVE is not among them: it turns on the live test, which is run by hand.
for name in ("BLUEPRINT_PINNED", "BLUEPRINT_RELEASE", "BLUEPRINT_VERSION"):
    os.environ.pop(name, None)
