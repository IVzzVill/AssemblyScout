"""Ruta nominal de la celda y utilidades geométricas sin dependencias ROS."""

from dataclasses import dataclass
from math import pi


@dataclass(frozen=True)
class Waypoint:
    """Punto de la cinta y orientación requerida al detenerse."""

    name: str
    x: float
    y: float
    yaw: float | None = None
    inspection_station: int | None = None


def wrap_angle(angle: float) -> float:
    """Normaliza un ángulo al intervalo [-pi, pi)."""
    return (angle + pi) % (2.0 * pi) - pi


# Ruta abierta: Inicio -> Celda 1 -> borde exterior -> Celda 2 -> Fin.
# Las barras azules atraviesan tramos rectos de cada parada.
# Ruta abierta alineada con las dos bandas de inspección.
# Ruta abierta vista desde el frente del robot: Inicio -> Celda 1 -> Celda 2 -> Fin.
MISSION_ROUTE = (
    Waypoint('inicio', 0.350, -0.100, 0.000),
    Waypoint('subida_inicio', 0.900, -0.100),
    Waypoint('celda_1', 0.900, 0.450, 0.000, inspection_station=1),
    Waypoint('salida_celda_1', 0.900, 1.200),
    Waypoint('borde_izquierdo', 1.750, 0.850),
    Waypoint('diagonal_superior', 2.100, 0.000),
    Waypoint('entrada_superior_celda_2', 2.450, -0.050),
    Waypoint('celda_2', 2.450, -0.550, -1.571, inspection_station=2),
    Waypoint('salida_celda_2', 2.450, -0.900),
    Waypoint('lateral_derecho', 0.000, -0.900),
    Waypoint('fin', 0.000, -0.350, 1.571),
)
