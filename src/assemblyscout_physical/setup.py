from setuptools import find_packages, setup


package_name = 'assemblyscout_physical'


setup(
    name=package_name,
    version='0.0.1',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        ('share/' + package_name + '/launch', ['launch/physical_robot.launch.py', 'launch/line_follow.launch.py', 'launch/physical_assistant.launch.py', 'launch/digital_twin.launch.py']),
        ('share/' + package_name + '/config', ['config/physical_ekf.yaml']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='zadrac',
    maintainer_email='ivanvazquezv@icloud.com',
    description='Arranque separado del robot físico AssemblyScout.',
    license='Apache-2.0',
    entry_points={'console_scripts': ['line_preview = assemblyscout_physical.line_preview:main',
                                      'station_calibrator = assemblyscout_physical.station_calibrator:main',
                                      'photo_transfer = assemblyscout_physical.photo_transfer:main',
                                      'digital_twin = assemblyscout_physical.digital_twin:main']},
)
