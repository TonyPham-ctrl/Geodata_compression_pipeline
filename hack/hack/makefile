all:
	g++ -std=c++17 -O2 reader_v2.cpp -o main.exe.zip -lz -DSTART_LINE=1 -DEND_LINE=100
	./main.exe.zip < input.csv

decode:
	python3 decode.py download.txt
