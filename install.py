"""
LMU Broadcasting - Install Script

This script helps set up the LMU Broadcasting application with Python 3.12 and PyTorch.
"""

import subprocess
import sys
import platform
import os

# Colors for output
RED = '\033[91m'
GREEN = '\033[92m'
YELLOW = '\033[93m'
BLUE = '\033[94m'
CYAN = '\033[96m'
RESET = '\033[0m'

def print_header(text):
    print(f"\n{CYAN}{'=' * 70}{RESET}")
    print(f"{CYAN}{text.upper()}{RESET}")
    print(f"{CYAN}{'=' * 70}{RESET}\n")

def print_success(text):
    print(f"{GREEN}✓ {text}{RESET}")

def print_error(text):
    print(f"{RED}✗ {text}{RESET}")

def print_info(text):
    print(f"{YELLOW}ℹ {text}{RESET}")

def print_step(text):
    print(f"{BLUE}→ {text}{RESET}")

def check_python_version():
    """Check if Python 3.12 or higher is installed."""
    try:
        version = subprocess.check_output([sys.executable, '--version']).decode().strip()
        print(f"{CYAN}Current Python: {version}{RESET}")
        return version
    except Exception as e:
        print_error(f"Cannot determine Python version: {e}")
        return None

def get_python_path():
    """Get Python executable path."""
    return sys.executable

def install_dependencies():
    """Install Python dependencies from requirements.txt."""
    try:
        print_info("Installing dependencies from requirements.txt...")
        result = subprocess.run(
            [sys.executable, '-m', 'pip', 'install', '-r', 'requirements.txt', '-q'],
            capture_output=True,
            text=True
        )
        
        if result.returncode == 0:
            print_success("All dependencies installed successfully!")
            return True
        else:
            print_error(f"Failed to install some dependencies")
            print(result.stderr)
            return False
    except Exception as e:
        print_error(f"Error installing dependencies: {e}")
        return False

def verify_pytorch():
    """Verify PyTorch installation."""
    try:
        import torch
        print_success(f"PyTorch installed: {torch.__version__}")
        
        if torch.cuda.is_available():
            print_success(f"GPU available: {torch.cuda.get_device_name(0)}")
        else:
            print_info("No GPU detected - using CPU mode")
        
        return True
    except ImportError:
        print_error("PyTorch not installed!")
        print_info("Run: pip install torch torchvision torchaudio")
        return False
    except Exception as e:
        print_error(f"PyTorch verification failed: {e}")
        return False

def verify_pyqt6():
    """Verify PyQt6 installation."""
    try:
        import PyQt6
        print_success(f"PyQt6 installed: {PyQt6.__version__}")
        return True
    except ImportError:
        print_error("PyQt6 not installed!")
        return False

def check_platform():
    """Check platform and provide specific instructions."""
    system = platform.system()
    
    if system == "Windows":
        return "Windows"
    elif system == "Darwin":
        return "macOS"
    else:
        return "Linux"

def main():
    """Main installation function."""
    print_header("LMU BROADCASTING INSTALLER")
    
    # Check Python version
    print_info("Checking Python version...")
    version = check_python_version()
    
    if not version:
        print_error("Cannot determine Python version")
        print_info("Please ensure Python 3.12+ is installed.")
        return
    
    # Parse version
    try:
        version_parts = version.split()[1].split('.')
        major, minor = int(version_parts[0]), int(version_parts[1])
    except (ValueError, IndexError) as e:
        print_error(f"Invalid Python version format: {e}")
        return
    
    if major < 3 or (major == 3 and minor < 12):
        print_error(f"Python 3.12 or higher required. Found Python {version}")
        print_info("Please install Python 3.12 from:")
        print_info(f"  https://www.python.org/downloads/release/python-312x/")
        print_info("")
        print_info(f"After installing Python 3.12, run this script again with:")
        print_info(f"  python setup.py install")
        return
    
    print_success(f"Python {version} is supported!")
    
    # Check platform
    system = check_platform()
    print_info(f"Platform: {system}")
    
    # Install dependencies
    print_header("INSTALLING DEPENDENCIES")
    
    if install_dependencies():
        # Verify installation
        print_header("VERIFYING INSTALLATION")
        
        print_step("Checking PyTorch...")
        pytorch_ok = verify_pytorch()
        
        print_step("Checking PyQt6...")
        pyqt6_ok = verify_pyqt6()
        
        # Summary
        print_header("INSTALLATION COMPLETE")
        
        if pytorch_ok and pyqt6_ok:
            print_success("All components installed successfully!")
            print_info("")
            print_info("To run LMU Broadcasting (ImGui dashboard):")
            print_info(f"  py -3.12 -m src.main_imgui")
            print_info("Or with mock data:")
            print_info(f"  py -3.12 -m src.main_imgui --mock")
        else:
            print_error("Some components failed verification")
            print_info("Please check the errors above and try again.")
    else:
        print_error("Installation failed. Please check error messages above.")

if __name__ == "__main__":
    main()
