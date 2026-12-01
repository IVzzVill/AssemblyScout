from setuptools import find_packages, setup

package_name = 'assemblyscout_autonomy'

setup(
    name=package_name,
    version='0.0.1',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='zadrac',
    maintainer_email='ivanvazquezv@icloud.com',
    description='Misión automática de inspección para AssemblyScout.',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'mission_controller = assemblyscout_autonomy.mission_controller:main',
            'line_vision = assemblyscout_autonomy.line_vision:main',
            'inspection_reporter = assemblyscout_autonomy.inspection_reporter:main',
            'report_chat = assemblyscout_autonomy.report_chat:main',
        ],
    },
)
