# Python
venv/
__pycache__/
*.pyc

# PyInstaller / Inno Setup build output (regenerate with build_installer.bat)
build/
dist/
installer_output/

# Third-party analyzer binary -- download separately, see README
mixxx-analyzer/*
!mixxx-analyzer/.gitkeep

# Runtime caches and generated reports (not source)
.music_organizer_cache.json
.djsplit_cache/
library_reports/

# Your own exported segments / test output -- not part of the app
out/
segments/
*_boundaries.csv
fixes.csv