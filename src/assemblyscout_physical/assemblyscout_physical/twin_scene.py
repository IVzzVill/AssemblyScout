"""Ajustes de geometría exclusivos de la escena del gemelo."""
import math
import xml.etree.ElementTree as ET


CURVE_SEGMENTS = {'route_celda_1_to_curva_salida', 'route_salida_celda_1_to_borde_izquierdo',
                  'route_borde_izquierdo_to_diagonal_superior'}


def shorten_first_station_curve(route, factor=0.5, anchor_y=0.45):
    """Comprime la salida de celda 1 respecto a su marca, sin mover las mesas."""
    if not 0.0 < factor <= 1.0:
        raise ValueError('El factor de la curva debe estar entre 0 y 1')
    for visual in route.findall('./link/visual'):
        name = visual.get('name', '')
        if name not in CURVE_SEGMENTS and not name.startswith('route_curva_salida_celda_1_'):
            continue
        pose = [float(v) for v in visual.findtext('pose').split()]
        size = [float(v) for v in visual.findtext('geometry/box/size').split()]
        half_x = size[0]*math.cos(pose[5])/2
        half_y = size[0]*math.sin(pose[5])/2
        x1, x2 = pose[0]-half_x, pose[0]+half_x
        y1, y2 = pose[1]-half_y, pose[1]+half_y
        def mapped(y):
            return anchor_y + (y-anchor_y)*factor if y > anchor_y else y
        y1, y2 = mapped(y1), mapped(y2)
        # Separar el tramo de la mesa de la celda 1 sin mover la marca roja.
        def away(x, y):
            by_y = max(0.0, min(1.0, (y-anchor_y)/0.12))
            by_x = max(0.0, min(1.0, (1.55-x)/0.65))
            return x - 0.06*by_y*by_x
        x1, x2 = away(x1, y1), away(x2, y2)
        pose[0], pose[1] = (x1+x2)/2, (y1+y2)/2
        pose[5] = math.atan2(y2-y1, x2-x1)
        size[0] = math.hypot(x2-x1, y2-y1)
        visual.find('pose').text = ' '.join(f'{v:.9f}' for v in pose)
        visual.find('geometry/box/size').text = ' '.join(f'{v:.9f}' for v in size)


def close_return_to_start(route):
    """Completa el retorno con una curva hasta el origen de la ruta nominal."""
    link = route.find('link')
    last = link.find("visual[@name='route_lateral_derecho_to_fin']")
    first = link.find("visual[@name='route_inicio_to_curva_1']")
    if last is None or first is None:
        raise ValueError('Faltan los extremos de la ruta del gemelo')
    def end(visual, sign):
        pose = [float(v) for v in visual.findtext('pose').split()]
        length = float(visual.findtext('geometry/box/size').split()[0])
        return (pose[0]+sign*length*math.cos(pose[5])/2,
                pose[1]+sign*length*math.sin(pose[5])/2)
    p0, p3 = end(last, 1), end(first, -1)
    p1, p2 = (p0[0], p3[1]), (p3[0]-.15, p3[1])
    def point(t):
        u = 1-t
        return tuple(u**3*p0[i]+3*u*u*t*p1[i]+3*u*t*t*p2[i]+t**3*p3[i] for i in (0, 1))
    for index in range(12):
        a, b = point(index/12), point((index+1)/12)
        length = math.hypot(b[0]-a[0], b[1]-a[1])
        yaw = math.atan2(b[1]-a[1], b[0]-a[0])
        visual = ET.SubElement(link, 'visual', {'name': f'route_return_closure_{index:02d}'})
        ET.SubElement(visual, 'pose').text = f'{(a[0]+b[0])/2:.9f} {(a[1]+b[1])/2:.9f} 0.003 0 0 {yaw:.9f}'
        geometry = ET.SubElement(visual, 'geometry')
        box = ET.SubElement(geometry, 'box')
        ET.SubElement(box, 'size').text = f'{length:.9f} 0.05 0.006'
        material = ET.SubElement(visual, 'material')
        ET.SubElement(material, 'ambient').text = '0.03 0.16 0.90 1'
        ET.SubElement(material, 'diffuse').text = '0.03 0.20 1.00 1'


def shorten_return(route):
    """Acerca el tramo de retorno a la mesa conservando la entrada a celda 2."""
    for visual in route.findall('./link/visual'):
        name = visual.get('name', '')
        if not name.startswith('route_') or name.startswith('route_return_closure_'):
            continue
        pose = [float(v) for v in visual.findtext('pose').split()]
        size = [float(v) for v in visual.findtext('geometry/box/size').split()]
        half_x, half_y = size[0]*math.cos(pose[5])/2, size[0]*math.sin(pose[5])/2
        x1, x2, y1, y2 = pose[0]-half_x, pose[0]+half_x, pose[1]-half_y, pose[1]+half_y
        def mapped(y):
            return -.55 + (y+.55)*.70 if y < -.55 else y
        y1, y2 = mapped(y1), mapped(y2)
        pose[0], pose[1], pose[5] = (x1+x2)/2, (y1+y2)/2, math.atan2(y2-y1, x2-x1)
        size[0] = math.hypot(x2-x1, y2-y1)
        visual.find('pose').text = ' '.join(f'{v:.9f}' for v in pose)
        visual.find('geometry/box/size').text = ' '.join(f'{v:.9f}' for v in size)


def route_segments(route):
    segments = []
    for visual in route.findall('./link/visual'):
        if not visual.get('name', '').startswith('route_'):
            continue
        pose = [float(v) for v in visual.findtext('pose').split()]
        length = float(visual.findtext('geometry/box/size').split()[0])
        dx, dy = length*math.cos(pose[5])/2, length*math.sin(pose[5])/2
        segments.append([pose[0]-dx, pose[1]-dy, pose[0]+dx, pose[1]+dy])
    return segments
