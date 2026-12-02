# LMU Broadcasting - Python 3.12 Setup Guide

## ⚠️ System Requirements

**Python 3.12 or higher is REQUIRED** for full functionality (PyTorch support).

---

## 📋 Setup Instructions

### Step 1: Install Python 3.12

**Windows:**
1. Download from: https://www.python.org/downloads/release/python-312x/
2. Run the installer
3. ✅ Check "Add Python 3.12 to PATH"
4. ✅ Check "Install launcher for all users"

**Verify installation:**
```bash
python --version
# Should show: Python 3.12.x
```

---

### Step 2: Install Dependencies

**Option A: Using setup.py (Recommended)**
```bash
python setup.py install
```

**Option B: Using pip directly**
```bash
pip install -r requirements.txt
```

---

### Step 3: Verify Installation

Run the installation script to verify everything is working:

```bash
python install.py
```

Expected output:
```
✓ PyTorch installed: 2.3.x
✓ GPU available: NVIDIA GPU (if available)
✓ PyQt6 installed: 6.6.x
```

---

## 🚀 Running the Application

```bash
# Method 1
python main.py

# Method 2
python -m src.main

# Method 3 (if installed)
lmu-broadcasting
```

---

## 📦 Required Packages

| Package | Version | Purpose |
|---------|---------|---------|
| **PyQt6** | >=6.6.0 | GUI Framework |
| **PyTorch** | >=2.3.0 | ML/LSTM features |
| **torchvision** | >=0.18.0 | Computer Vision |
| **torchaudio** | >=2.3.0 | Audio processing |
| **numpy** | >=1.26.0 | Numerical computing |
| **scikit-learn** | >=1.3.0 | ML algorithms |
| **matplotlib** | >=3.8.0 | Visualization |
| **seaborn** | >=0.12.0 | Advanced plotting |

---

## ⚙️ GPU Support (Optional)

If you have an NVIDIA GPU, PyTorch will automatically use it for faster ML inference.

To verify:
```python
import torch
print(torch.cuda.is_available())  # Should print True if GPU available
print(torch.cuda.get_device_name(0))
```

---

## 🔧 Troubleshooting

### Issue: "Python 3.12 or higher required"
**Solution:** Install Python 3.12 from https://www.python.org/downloads/

### Issue: "PyTorch not installed"
**Solution:** 
```bash
pip install torch torchvision torchaudio
```

### Issue: "DLL load failed" (Windows)
**Solution:** This is a known Windows + PyTorch issue. You can:
1. Update PyTorch to the latest version
2. Run Python as Administrator
3. Or use CPU mode (ML features disabled)

### Issue: "ModuleNotFoundError: No module named 'src'"
**Solution:** Add src to Python path:
```bash
set PATH=%PATH%;E:\GITHUB\PYTHON-LMUBROADCASTING\src
```

---

## 🌐 Platform-Specific Notes

### Windows
- Use `py -3.12` to run Python 3.12
- For virtual environments: `py -3.12 -m venv venv`
- Activate: `venv\Scripts\activate`

### macOS
- Python 3.12+ is available via Homebrew
- Use: `python3 --version`

### Linux
- Install via: `sudo apt install python3.12 python3.12-venv`
- Use: `python3.12 --version`

---

## 📄 License & Credits

LMU Broadcasting is an open-source project for Le Mans Ultimate racing simulation broadcasting.

---

**Last Updated:** 2025-04-15
