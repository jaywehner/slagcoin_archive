BASE_URL="https://web.archive.org/web/20170807192022/http://www.slagcoin.com/joystick"

DIRS=(
  "attributes_brands"
  "basic"
  "box"
  "brand_controllers"
  "decoration"
  "example1"
  "example2"
  "example3"
  "introduction"
  "joystick_components"
  "joystick_p"
  "layout"
  "nav"
  "pad"
  "pcb_diagrams"
  "pcb_wiring"
  "restrictors"
  "tools"
)

for DIR in "${DIRS[@]}"; do
  echo "==> Downloading: $DIR"
  mkdir -p "joystick/$DIR"
  wget \
    -r -l 3 -nd -nc \
    --accept "png,jpg,jpeg,gif,svg,pdf,html,htm,css,js" \
    --directory-prefix="joystick/$DIR" \
    --wait=10 \
    --random-wait \
    --retry-connrefused \
    --waitretry=30 \
    --tries=10 \
    -e robots=off \
    --no-parent \
    --limit-rate=100k \
    "$BASE_URL/$DIR/"
  echo "==> Done: $DIR"
done

echo "All directories downloaded!"
