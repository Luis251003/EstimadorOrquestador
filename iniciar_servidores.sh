
#!/bin/bash

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

cd "$SCRIPT_DIR/../frontend_ai" || exit 1

npm run dev -- "$@"

resultado=$?

if [ "$resultado" -ne 0 ]; then
    echo "El servidor terminó con errores (código: $resultado)."
fi

exit "$resultado"
