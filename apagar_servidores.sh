
#!/bin/bash

echo "========================================================"
echo "  Deteniendo procesos en puertos 8002 (Backend), 5175 (Frontend) y 4175 (Vista previa)..."
echo "========================================================"

for puerto in 8002 5175 4175; do
    pids=$(lsof -ti "tcp:$puerto" -sTCP:LISTEN 2>/dev/null | sort -u)

    if [ -n "$pids" ]; then
        while IFS= read -r pid; do
            if kill -0 "$pid" 2>/dev/null; then
                kill -9 "$pid" 2>/dev/null
                echo "Proceso PID $pid detenido (puerto $puerto)."
            fi
        done <<< "$pids"
    else
        echo "No hay procesos activos en el puerto $puerto."
    fi
done

echo ""
echo "========================================================"
echo "  Proceso de apagado finalizado."
echo "========================================================"

sleep 3
