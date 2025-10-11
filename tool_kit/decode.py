# decode_file.py
import sys, base64, gzip, io

def main(path):
    name = None
    gzip_flag = False
    data_lines = []
    in_data = False
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if line == "-----BEGIN FILE-----":
                name = None
                gzip_flag = False
                data_lines = []
                in_data = False
            elif line.startswith("Name: "):
                name = line[len("Name: "):].strip()
            elif line.startswith("Gzip: "):
                gzip_flag = line[len("Gzip: "):].strip().lower().startswith("y")
            elif line == "-----DATA-----":
                in_data = True
            elif line == "-----END FILE-----":
                # decode one block
                b = base64.b64decode("".join(data_lines))
                if gzip_flag:
                    b = gzip.GzipFile(fileobj=io.BytesIO(b), mode="rb").read()
                out = name or "output.bin"
                with open(out, "wb") as w:
                    w.write(b)
                print(f"Wrote {out} ({len(b)} bytes)")
                # ready for possible next block
                name = None
                gzip_flag = False
                data_lines = []
                in_data = False
            elif in_data:
                if line: data_lines.append(line)

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python decode_file.py download.txt")
        sys.exit(1)
    main(sys.argv[1])
