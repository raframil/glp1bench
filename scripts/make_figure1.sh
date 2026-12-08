#!/bin/sh
# Render paper/figures/fig1_example.html (Figure 1, the running example) to a vector PDF with
# headless Chrome. The fonts are the ACM template's Libertine and Biolinum, copied from the TeX
# bundle into paper/figures/fonts/ (not tracked). The page size is set in the HTML (@page).
set -eu
cd "$(dirname "$0")/../paper/figures"
CHROME="${CHROME:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
"$CHROME" --headless=new --disable-gpu --allow-file-access-from-files --no-pdf-header-footer \
  --print-to-pdf=fig1_example.pdf "file://$PWD/fig1_example.html" 2>/dev/null
echo "wrote paper/figures/fig1_example.pdf"
