from PIL import Image

from assemblyscout_physical.physical_dataset import audit_catalog


def test_groups_nearby_same_camera_together_and_reports_missing_categories(tmp_path):
    folder = tmp_path / 'CORRECTO CELDA 1'
    folder.mkdir()
    for name, stamp in [('a.jpg', '2026:12:05 16:00:00'),
                        ('b.jpg', '2026:12:05 16:00:08'),
                        ('c.jpg', '2026:12:05 16:10:00')]:
        exif = Image.Exif()
        exif[272] = 'camera'
        exif[36867] = stamp
        Image.new('RGB', (12, 8)).save(folder / name, exif=exif)
    result = audit_catalog(tmp_path)
    assert result['total_imagenes'] == 3
    assert result['categorias']['celda1_correcto'] == {'imagenes': 3, 'grupos_provisionales': 2}
    assert not result['listo_para_separacion_independiente']
    assert len({item['sha256'] for item in result['imagenes']}) == 3
