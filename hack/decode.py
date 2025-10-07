import sys

# Input CSV file (adjust path if needed)
csv_file = 'outputs/output_ilp_v3-2.csv'  # Your large CSV file
output_cpp_snippet = 'array.cpp'  # Output file with the C++ code

# Read the entire CSV as raw text (preserves exact lines and \n)
with open(csv_file, 'r', encoding='utf-8') as f:
    raw_content = f.read()

# For raw string literal R"( ... )", no escaping needed for \n or most chars (handles " as-is).
# But to be safe, escape \ to \\ (rare in CSV data)
escaped_content = raw_content.replace('\\', '\\\\')

# Write the C++ code with single flat string literal
with open(output_cpp_snippet, 'w') as out:
    out.write('const char* output = "(')
    out.write(escaped_content)  # The full CSV content with \\n symbols
    out.write(')";\n\n')  # Close raw literal

print(f"Generated {output_cpp_snippet} with full CSV embedded as flat string literal.")
print("The const char* output = R\"( <entire csv> )\"; includes all lines with their original \\n.")
print("Compile with: g++ -O3 -std=c++11 -o fast_writer flat_string_array.cpp")
print("Run with: ./fast_writer > copy.csv 2> timing.log")
print("This will output the exact CSV with timing on stderr.")


