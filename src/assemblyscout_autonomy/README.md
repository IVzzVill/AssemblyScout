# AssemblyScout — Navegación e inspección autónoma

Este paquete implementa el seguimiento de ruta, la misión de inspección y la generación de reportes en la simulación.

## Funcionamiento

La cámara de navegación detecta la cinta de la pista y proporciona información para controlar la base. Las marcas de estación activan las paradas de inspección. En cada celda, el brazo posiciona la cámara Yuji para capturar la pieza; al finalizar, el robot continúa su recorrido.

Los sensores de proximidad apoyan la detección y evasión de obstáculos. El visor muestra información de la ruta y las lecturas de los sensores.

## Reportes

Cada recorrido genera un reporte con las capturas de ambas celdas, los resultados, la criticidad y la fecha. Los archivos se guardan en `~/assemblyscout_ws/reports/` e incluyen `celda_1.png`, `celda_2.png`, `resultado.json` y `reporte.html`. El acceso `ultimo/` apunta al reporte más reciente.

Cuando Ollama y Qwen están disponibles, el sistema incorpora una conclusión en lenguaje natural y permite consultar los reportes desde el chat local.

## Ejecución

```bash
cd ~/assemblyscout_ws
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 launch robot_description gazebo.launch.py use_joystick:=false use_rviz:=false arrange_windows:=false use_autonomy:=true enable_arm:=true
```

Para la operación del robot real, consulta [assemblyscout_physical](../assemblyscout_physical/README.md).
