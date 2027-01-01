"""Setup script for LMU Broadcasting - Professional TV Style"""
from setuptools import setup, find_packages

setup(
    name="lmu-broadcasting",
    version="2.1.0b10",  # Experimental Windows release
    description="LMU Broadcasting System - Professional TV Style with AI Autopilots",
    long_description=open("ARCHITECTURE.md", encoding="utf-8").read(),
    long_description_content_type="text/markdown",
    author="LMU Broadcasting Team",
    packages=find_packages(),
    package_data={'src.narrador_lmu': ['banner.html', 'audio.html']},
    data_files=[('share/lmu-broadcasting', ['manifest.md'])],
    python_requires=">=3.12,<3.13",
    install_requires=[
        "imgui_bundle>=1.92.4",
        "PyQt6>=6.6.0",
        "websockets>=12.0",
        "requests>=2.31.0",
        "loguru>=0.7.0",
        "numpy>=1.26.0",
        "scikit-learn>=1.3.0",
        "torch>=2.3.0",  # PyTorch for LSTM/ML features
        "matplotlib>=3.8.0",
        "seaborn>=0.12.0",
    ],
    extras_require={
        "dev": ["pytest>=7.0.0", "pytest-asyncio>=0.21.0", "pytest-timeout>=2.2"],
    },
    entry_points={
        "console_scripts": [
            "lmu-broadcasting=src.main_imgui:main",
        ],
    },
    classifiers=[
        "Development Status :: 4 - Beta",
        "Environment :: Console",
        "Environment :: Win32 (MS Windows)",
        "Environment :: X11 Applications",
        "Environment :: MacOS X",
        "Intended Audience :: End Users/Desktop",
        "License :: OSI Approved :: MIT License",
        "Operating System :: Microsoft :: Windows",
        "Programming Language :: Python :: 3.12",
        "Topic :: Multimedia :: Video",
        "Topic :: Scientific/Engineering :: Artificial Intelligence",
    ],
)