crusher:
	g++ -O3 -DNDEBUG -std=c++17 -march=native -o v4/crusher_general v4/crusher_general.cpp
	./v4/crusher_general < tests/The_Real_One.txt > outputs/crusher_general.csv
	python3 validate.py --input tests/The_Real_One.txt --output outputs/The_Real_One.csv

para:
	/opt/homebrew/opt/llvm/bin/clang++ -O3 -std=gnu++17 -march=native -fopenmp -L/opt/homebrew/opt/libomp/lib -I/opt/homebrew/opt/libomp/include -o v4/compressor v4/crusher_para.cpp
	./v4/compressor < tests/The_Real_One.txt > outputs/The_Real_One.csv
	python3 validate.py --input tests/The_Real_One.txt --output outputs/The_Real_One.csv


profiler:
	g++ -O3 -std=c++17 v5/profiler.cpp -o v5/profiler
	./v5/profiler tests/input2.txt --out-prefix v5/data/stats 

policy:
	g++ -O3 -std=c++17 -march=native -o v5/policy v5/policy.cpp
	./v5/policy --blocks v5/data/stats_blocks.csv --labels v5/data/stats_labels.csv --pz 4 --out v5/data/policies.csv --fm_mix_t 0.8 --zcoh_full 0.85 --zcoh_cap4 0.60 \
	--run_thick_t 0.60 --min_volume_easy 4 --min_volume_hard 8 --band_t_easy 2 --band_t_hard 3 --timebox_exact_mix 0.90

compress:
	g++ -O3 -std=gnu++17 -march=native -o v5/compressor v5/compressor.cpp
	./v5/compressor --model tests/input2.txt --policies v5/data/policies.csv > compressed.txt

eval:
	python3 validate.py --input tests/The_Real_One.txt --output outputs/best.csv


infer:
	python3 tools/infer.py tests/The_Real_One.txt --alpha 0.5 --w1 0.4 --w2 0.3 --w3 0.3 --out-prefix stats