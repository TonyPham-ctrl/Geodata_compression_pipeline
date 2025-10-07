# main.py — entry point
from Input import CompressorController

def main():
    cc = CompressorController()
    cc.takeInput()
    cc.runCompressor()
    cc.writeOutput()

if __name__ == "__main__":
    main()
