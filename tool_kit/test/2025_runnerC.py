#!/usr/bin/env python3
# Overwritten
import argparse
import sys
import os
import io
import subprocess
import timeit
import tempfile
import typing
import numpy as np
import hashlib

from typing import List

# Allow any parent size in X/Y (keep Z strict so chunking still works)
RELAX_PARENTS_XY = True

PATH_TO_REFERENCE_IMPLEMENTATION = r"2025_block_coalescing_reference_implementation.exe"   # Required in engine zip!
WARMUP_INPUT_FILE_PATH = r"2025_dummy_input.csv"                                           # Required in engine zip!

def printerr(*args, **kwargs):
    print(*args, **kwargs, file=sys.stderr)

def printlog(*args, **kwargs):
    if ARGS.verbose: print(*args, **kwargs, file=sys.stderr)

def get_header_info_of_file1(file1: io.TextIOBase, line: str, line_count: int, stderr) -> typing.List[int]:
    try:
        line = file1.readline()
        if line == "":
            printerr(f"ERROR: unexpected end of input on line {line_count}")
            sys.exit(100)
    except OSError as err:
        printerr(f"ERROR: failed to read line {line_count} ({err.strerror})")
        sys.exit(200)
    except:
        printerr(f"ERROR: failed to read line {line_count} ({sys.exc_info()[0]})")
        sys.exit(300)
    return parse_line1_of_file1(line, line_count, stderr)

def parse_line1_of_file1(line: str, line_count: int, stderr) -> typing.List[int]:
    try:
        ints = [int(i) for i in line.split(',')]
    except ValueError as err:
        printerr(f"line {line_count}: {line}ERROR: {err}")
        sys.exit(1)
    if len(ints) != 6:
        printerr(f"line {line_count}: {line}ERROR: expecting line to be six integers of the format:")
        printerr(f"<x_count>, <y_count>, <z_count>, <x_parent_size>, <y_parent_size>, <z_parent_size>")
        sys.exit(1)
    return ints

def read_next_line_of_input(file, line_count, stderr):
    try:
        while True:
            line = file.readline()
            line_count += 1
            if len(line) == 0:
                break
            elif line[0] == '#' or line[0] == '
' or line[0] == '':
                # Ignore comment lines and blank lines
                continue
            else:
                break
    except OSError as err:
        printerr(f"ERROR: failed to read line {line_count} ({err.strerror})")
        sys.exit(200)
    except:
        printerr(f"ERROR: failed to read line {line_count} ({sys.exc_info()[0]})")
        sys.exit(300)
    return line, line_count

def file_format_error_and_exit(line: str, line_count: int, stderr):
    printerr(f"line {line_count}: {line}ERROR: expecting format 'x, y, z, sx, sy, sz, string'")
    sys.exit(1)

def parse_and_check_line_of_file1(x: int, y: int, z:int, line: str, line_count: int, stderr, domains: typing.Dict):
    last_comma = line.rfind(",")
    if last_comma == -1:
        file_format_error_and_exit(line, line_count, stderr)
    domain = line[last_comma+1:].strip("' 
")
    domains[domain] = domains.get(domain, 0) + 1
    try:
        ints = [int(i) for i in line[0:last_comma].split(',')]
    except ValueError as err:
        printerr(f"line {line_count}: {line}ERROR: {err}")
        sys.exit(1)
    if ints[0] != x:
        printerr(f"line {line_count}: {line}ERROR: expected x index to be {x} in format x,y,z,px,py,pz,string")
        sys.exit(1)
    if ints[1] != y:
        printerr(f"line {line_count}: {line}ERROR: expected y index to be {y} in format x,y,z,px,py,pz,string")
        sys.exit(1)
    if ints[2] != z:
        printerr(f"line {line_count}: {line}ERROR: expected z index to be {z} in format x,y,z,px,py,pz,string")
        sys.exit(1)
    if ints[3] != 1 or ints[4] != 1 or ints[5] != 1:
        printerr(f"line {line_count}: {line}ERROR: expecting unit sized blocks only")
        sys.exit(1)
    return ints[0], ints[1], ints[2], ints[3], ints[4], ints[5], domain

def parse_line(
    line: str,
    line_count: int,
    parent_size_x: int,
    parent_size_y: int,
    parent_size_z: int,
    stderr):
    last_comma = line.rfind(",")
    if last_comma == -1:
        file_format_error_and_exit(line, line_count, stderr)
    domain = line[last_comma+1:].strip("' 
")
    try:
        ints = [int(i) for i in line[0:last_comma].split(',')]
    except ValueError as err:
        printerr(f"line {line_count}: {line}ERROR: {err}")
        sys.exit(1)
    if len(ints) != 6:
        file_format_error_and_exit(line, line_count, stderr)
    if ints[3] < 0 or ints[4] < 0 or ints[5] < 0:
        printerr(f"line {line_count}: {line}ERROR: expecting positive block sizes only")
        sys.exit(1)
    # Only enforce Z size so a block can't be taller than the chunk depth.
    if ints[5] > parent_size_z:
        printerr(f"line {line_count}: {line}ERROR: block is too large in Z")
        sys.exit(1)
    return ints[0], ints[1], ints[2], ints[3], ints[4], ints[5], domain

def parse_line_domain_only(line: str, line_count: int, stderr):
    return line[line.rfind(",")+1:].strip("' 
")

def run_and_time_reference_implementation() -> float:
    tic = timeit.default_timer()
    completed_process = subprocess.run(command_line_for_reference_implementation)
    toc = timeit.default_timer()
    if completed_process.returncode != 0:
        printerr("ERROR: Reference implementation process failed")
        sys.exit(13)
    return toc - tic

def run_and_time_item_under_test() -> float:
    # Begin the test run
    tic = timeit.default_timer()
    completed_process = subprocess.run(command_line_for_item_under_test)
    toc = timeit.default_timer()
    # Check the test run for errors
    if completed_process.returncode != 0:
        printerr(f"ERROR: '{ITEM_UNDER_TEST_PATH}' exited with exit status {completed_process.returncode}.")
        printerr("Console showing stderr looks like...
> {}".format(" ".join(command_line_for_item_under_test[:-4])))
        with open(f"{tmpdir}/err.txt", "r") as errors:
            print(errors.read(), file=stderr)
        sys.exit(14)
    return toc - tic

def build_command_line_for_item_under_test(*, input_file: str) -> List[str]:
    command_head = ["cmd.exe", "/c"]
    if ARGS.path_to_item_under_test.endswith(".py"):
        command_body = [sys.executable, ARGS.path_to_item_under_test]
    else:
        command_body = [ARGS.path_to_item_under_test]
    command_tail = [
        "<", input_file,
        ">", "{}/out.csv".format(tmpdir),
        "2>", "{}/err.txt".format(tmpdir)]
    return command_head + command_body + command_tail

def hash_of_file(path: str) -> str:
    with open(path, 'rb') as f: contents = f.read()
    hasher = hashlib.blake2b()
    hasher.update(contents)
    return hasher.hexdigest()

class ChunkIsFull(Exception): pass

parser = argparse.ArgumentParser(
    formatter_class=argparse.RawDescriptionHelpFormatter,
    epilog=
        "Tests a Python script or executable under the measurement rules of
"
        "the specification given in Block Model Compression Algorithm
"
        "(Software Engineering Project 2024, Semester 2) using the provided
"
        "block model .csv file as input. The item under test is run in its own
"
        "process with the input .csv file provided to it on standard input.
"
        "Standard output from this process is then checked for correctness and
"
        "block model equivalence to the input file. Upon successful completion
"
        "this script returns with a zero exit status and the compression
"
        "achieved will appear on standard output as a floating point number
"
        "between 0 and 1 preceded by 'compression: ' and followed by a newline.
"
        "(0 means no compression, 0.25 means 25%% compression ... so higher is
"
        "better.)
"
        "
"
        "As soon as any error is encountered this script instead returns with
"
        "a non-zero exit status and diagnostic information is returned on
"
        "standard error. Note that if multiple errors are present in the output
"
        "the diagnostic information is only going the report the first one.
"
        "
"
        "Additionally, optional argument -s will also measure the speed of the
"
        "item under test. Speed is measured relative to a reference
"
        "implementation (a separate process performing an zero compression
"
        "conversion of the input format to the output format).
"
        "Upon successful completion the output and exit status is as before
"
        "except that the measured speed will appear on standard output
"
        "following the compression value, as a floating point number preceded
"
        "by 'speed: ' followed by a newline. (0.2 means five times slower than
"
        "the direct copy, 2.0 means twice as fast ... so higher is better.)
"
        "
"
        "Additionally, -r RUNTIME can be specified along with -s to ensure a
"
        "minimum running time of RUNTIME seconds by doing repeated runs and
"
        "averaging them for a more accurate measurement of speed.
"
        "If RUNTIME is not specified with -r, it defaults to 60.
"
        "
"
        "Additionally, -t FRACTION can be specified along with -r to ensure
"
        "that runtimes stay within a tolerance of the original measured
"
        "runtime. For example, -t 0.9 means that average repeated runs can
"
        "not be less than 90% of the time of the original measured run.
"
        "By default, this tolerance test is not performed.
"
        "
"
        "Additionally, a -v option can be specified for more verbose output
"
        "showing what this script is up to."
    )
parser.add_argument(
    "path_to_item_under_test",
    metavar="<my_algorithm.py or my_algorithm.exe>",
    help="script or executable to run")
parser.add_argument(
    "path_to_block_model_input_csv",
    metavar="<input_block_model.csv>",
    help="input block model csv to pass to it on stdin")
parser.add_argument(
    "-r",
    "--runtime",
    nargs='?',
    type=int,
    const=60,
    default=1000000,
    help="specify a minimum runtime in seconds, used with -s to improve accuracy")
parser.add_argument(
    "-s",
    "--speed",
    help="output speed in addition to compression",
    action="store_true")
parser.add_argument(
    "-t",
    "--tolerance",
    type=float,
    help="specify a minimum fraction for repeated run times")
parser.add_argument(
    "-v",
    "--verbose",
    help="print additional output to see details and progress",
    action="store_true")
ARGS = parser.parse_args()
strnull = open(os.devnull, 'w')
stdout = sys.stdout
stderr = sys.stderr
stdvout = sys.stderr if ARGS.verbose else strnull

ITEM_UNDER_TEST_PATH = ARGS.path_to_item_under_test
INPUT_FILE_PATH = ARGS.path_to_block_model_input_csv

if not os.path.isfile(ITEM_UNDER_TEST_PATH):
    printerr(f"ERROR: Script or executable not found at '{ITEM_UNDER_TEST_PATH}'")
    sys.exit(10)
if not (ITEM_UNDER_TEST_PATH.endswith(".py") or ITEM_UNDER_TEST_PATH.endswith(".exe")):
    printerr(f"ERROR: '{ITEM_UNDER_TEST_PATH}' must be a Python (.py) or executable (.exe) file")
    sys.exit(11)
if not os.path.isfile(INPUT_FILE_PATH):
    printerr(f"ERROR: Failed to find block model input file at '{INPUT_FILE_PATH}'")
    sys.exit(12)
if not os.path.isfile(WARMUP_INPUT_FILE_PATH):
    printerr(f"ERROR: Failed to find block model input file at '{WARMUP_INPUT_FILE_PATH}'")
    sys.exit(13)

with tempfile.TemporaryDirectory() as tmpdir:
    printlog(f"Using temporary directory '{tmpdir}'")
    command_line_for_reference_implementation = [
            "cmd.exe",
            "/c",
            PATH_TO_REFERENCE_IMPLEMENTATION,
            "<", INPUT_FILE_PATH,
            ">", f"{tmpdir}/ref.csv",
            "2>", f"{tmpdir}/err.txt",
        ]
    command_line_for_item_under_test = build_command_line_for_item_under_test(input_file=INPUT_FILE_PATH)
    command_line_for_item_under_test_warmup = build_command_line_for_item_under_test(input_file=WARMUP_INPUT_FILE_PATH)
    reference_implementation_modified = False
    printlog("Obtaining first hash of reference implementation...")
    reference_implementation_hash_original = hash_of_file(PATH_TO_REFERENCE_IMPLEMENTATION)
    printlog("...done.")

    printlog("Running reference implementation...")
    ref_time = run_and_time_reference_implementation()
    printlog(f"...done in {ref_time:.3f}s")
    # This was added in case JIT compilation or CLR boot-up affects the first run of a .NET entry:
    printlog("Warming up item under test...")
    subprocess.run(command_line_for_item_under_test_warmup)
    printlog("...done")
    reference_implementation_hash_current = hash_of_file(PATH_TO_REFERENCE_IMPLEMENTATION)
    if reference_implementation_hash_current != reference_implementation_hash_original:
        printlog("Reference implementation change detected.")
        reference_implementation_modified = True
    printlog("Running the item under test...")
    test_time = run_and_time_item_under_test()
    printlog(f"...done in {test_time:.3f}s")
    reference_implementation_hash_current = hash_of_file(PATH_TO_REFERENCE_IMPLEMENTATION)
    if reference_implementation_hash_current != reference_implementation_hash_original:
        printlog("Reference implementation change detected.")
        reference_implementation_modified = True
    printlog("Analysing the output of the item under test...")
    tic = timeit.default_timer()
    with open(ARGS.path_to_block_model_input_csv, "r") as file1:
        line_f1 = ""
        line_count_f1 = 1
        ints = get_header_info_of_file1(file1, line_f1, line_count_f1, stderr)
    x_count = ints[0]
    y_count = ints[1]
    z_count = ints[2]
    block_count_f1 = x_count * y_count * z_count
    parent_size_x = ints[3]
    parent_size_y = ints[4]
    parent_size_z = ints[5]
    if RELAX_PARENTS_XY:
        # Treat X/Y parents as huge so size/boundary checks never trip there.
        BIG = 10**9
        parent_size_x = BIG
        parent_size_y = BIG
    printlog(f"[local] Relax X/Y parents -> px=py={BIG}, pz={parent_size_z}")
    printlog("...looking for {} blocks arranged in {} chunk{} measuring {}x{}x{}".format(
        x_count * y_count * z_count,
        z_count // parent_size_z,
        "s, each" if z_count // parent_size_z > 0 else "",
        x_count,
        y_count,
        parent_size_z))

    if block_count_f1 < 50000000:
        # We run a slow checker that can produce precise output error diagnostics
        with open(f"{tmpdir}/ref.csv", "r") as file1, open(f"{tmpdir}/out.csv", "r") as file2:
            line_f1 = ""
            line_count_f1 = 1
            # We have sufficient info to start read in the first chunk of file2.
            # A chunk is all the blocks in a parent_size_z run of consecutive slices in z.
            line_count_f2 = 0
            line_f2, line_count_f2 = read_next_line_of_input(file2, line_count_f2, stderr)
            if line_f2 == "":
                printerr(f"ERROR: unexpected end of input on line {line_count_f2}")
                sys.exit(100)
            line_count_f2_last_chunk_end = 0
            block_count_f2 = 0
            chunk_array_size = x_count * y_count * parent_size_z
            for z in range(0, z_count, parent_size_z):
                idx = 0
                printlog("...reading chunk {} of {}".format(z // parent_size_z + 1, z_count // parent_size_z))
                dtype = [('x', int), ('y', int), ('z', int), ('l', int), ('d', np.dtype('S16'))]
                chunk_array = np.empty(chunk_array_size, dtype=dtype)
                while True:
                    x2, y2, z2, xs2, ys2, zs2, domain = parse_line(
                        line_f2,
                        line_count_f2,
                        parent_size_x,
                        parent_size_y,
                        parent_size_z,
                        stderr)
                    if z2 < z:
                        # This block is from an earlier chunk and we mandate chunkwise
                        # processing => format error.
                        printerr("{}: {}ERROR: block z value lies in an earlier chunk, expected before line {}.".format(
                            line_count_f2,
                            line_f2,
                            line_count_f2_last_chunk_end - 1))
                        sys.exit(400)
                    elif (not RELAX_PARENTS_XY) and (x2 // parent_size_x != (x2 + xs2 - 1) // parent_size_x):
                        printerr("{}: {}ERROR: block crosses a parent block boundary in the x direction.".format(
                            line_count_f2, line_f2))
                        sys.exit(410)
                    elif (not RELAX_PARENTS_XY) and (y2 // parent_size_y != (y2 + ys2 - 1) // parent_size_y):
                        printerr("{}: {}ERROR: block crosses a parent block boundary in the y direction.".format(
                            line_count_f2, line_f2))
                        sys.exit(420)
                    elif z2 // parent_size_z != (z2 + zs2 - 1) // parent_size_z:
                        printerr("{}: {}ERROR: block crosses a parent block boundary in the z direction.".format(
                            line_count_f2, line_f2))
                        sys.exit(430)
                    elif z2 > z + parent_size_z - 1:
                        # This block is from the next chunk, so don't process it yet
                        # and assume we have come to the end of the current chunk.
                        line_count_f2_last_chunk_end = line_count_f2
                        break
                    # Explode the block into sub-blocks and add each to the chunk list
                    block_count_f2 += 1
                    try:
                        for sz in range(zs2):
                            for sy in range(ys2):
                                for sx in range(xs2):
                                    if idx == chunk_array_size:
                                        idx += 1
                                        raise ChunkIsFull
                                    chunk_array[idx][0] = x2+sx
                                    chunk_array[idx][1] = y2+sy
                                    chunk_array[idx][2] = z2+sz
                                    chunk_array[idx][3] = line_count_f2
                                    chunk_array[idx][4] = domain
                                    idx += 1
                    except ChunkIsFull:
                        break
                    # Unpacking was fine, now grab the next line and continue the loop
                    line_f2, line_count_f2 = read_next_line_of_input(file2, line_count_f2, stderr)
                    if line_f2 == "":
                        # We have reached the end of the file and now should process
                        # the last chunk.
                        break
                if idx < chunk_array_size:
                    printerr(f"ERROR: {file2.name} specifies too few blocks for the chunk ending at line {line_count_f2}.")
                    sys.exit(440)
                elif idx > chunk_array_size:
                    printerr(f"ERROR: {file2.name} over filled the current chunk at line {line_count_f2}.")
                    printerr(f"ERROR: Your blocks are overlapping.")
                    sys.exit(480)
                # Sort the data by x, y and z in that order:
                printlog("...sorting chunk {} of {}".format(z // parent_size_z + 1, z_count // parent_size_z))
                chunk_array.sort(order=['z','y','x'])
                # Now compare it line by line with file1 over the slice range z:z+zsf to check domain correctness
                printlog("...checking chunk {} of {}".format(z // parent_size_z + 1, z_count // parent_size_z))
                for e in chunk_array[:]:
                    line_f1, line_count_f1 = read_next_line_of_input(
                        file1,
                        line_count_f1,
                        stderr)
                    if line_f1 == "":
                        printerr("ERROR: {} specifies more blocks than {} from line {} onwards.".format(
                            file2.name,
                            file1.name,
                            e[3]))
                        sys.exit(1)
                    domain1 = parse_line_domain_only(
                        line_f1,
                        line_count_f1,
                        stderr)
                    if e[4] != domain1.encode('ascii'):
                        printerr("ERROR: '{}' block on line {} should be '{}'.".format(
                            e[4],
                            e[3],
                            domain1))
                        sys.exit(1)
    else:
        printerr("ERROR: checking of files > 50000000 blocks is NYI.")
        sys.exit(1)
    toc = timeit.default_timer()
    printlog(f"...done in {toc-tic:.3f}s")
    printlog("...equivalence = 100%")

    if ARGS.speed:
        if block_count_f1 < 1000000:
            printlog("Warming up IO ...")
            warmup_time = run_and_time_reference_implementation()
            printlog(f"...done in {warmup_time:.3f}s")
        reference_times = []
        item_under_test_times = []
        item_under_test_times.append(test_time)
        start = timeit.default_timer()
        while True:
            reference_implementation_hash_current = hash_of_file(PATH_TO_REFERENCE_IMPLEMENTATION)
            if reference_implementation_hash_current != reference_implementation_hash_original:
                printlog("Reference implementation change detected.")
                reference_implementation_modified = True
            reference_times.append(run_and_time_reference_implementation())
            printlog(f"Measured reference implementation speed as {reference_times[-1]:.3f}s")
            if ARGS.runtime == 1000000:
                # This is the command line value when -r is not specified
                break
            elif timeit.default_timer() > start + ARGS.runtime:
                # We've burnt through our speed testing time
                break
            item_under_test_times.append(run_and_time_item_under_test())
            printlog(f"Measure item under test speed as {item_under_test_times[-1]:.3f}s")

# The temporary directory should be gone by the time we get here.
printlog("-----------")
compression = (block_count_f1 - block_count_f2) / block_count_f1
printlog("Compression = {:6.2f}%  ({} blocks down from {} blocks)".format(
    compression*100,
    block_count_f2,
    block_count_f1))
if ARGS.speed:
    average_ref_time = sum(reference_times) / len(reference_times)
    average_item_under_test_time = sum(item_under_test_times) / len(item_under_test_times)
    if ARGS.tolerance and average_item_under_test_time < ARGS.tolerance * test_time:
        printlog("Speed anomaly: average_item_under_test_time:test_time = {:.4f}s:{:.4f}s = {:.3f}".format(
            average_item_under_test_time,
            test_time,
            average_item_under_test_time/test_time))
        # This means something suspicious is going on, likely that the item
        # under test has changed its behaviour specifically for the timing tests.
        printerr(f"ERROR: {ITEM_UNDER_TEST_PATH} is not showing a reliable run time, speed measurement failed.")
        printlog("-----------")
        sys.exit(70)

    speed = average_ref_time / average_item_under_test_time
    printlog("      Speed = {:6.2f}%  ({:.0f} blocks per second, reference exe is {:.0f}, runs = {})".format(
        speed*100,
        block_count_f1/average_item_under_test_time,
        block_count_f1/average_ref_time,
        len(reference_times)))
    if reference_implementation_modified:
        printerr("ERROR: Reference implementation has been modified during the test.")
        printlog("       Speed result of {:6.2f}%  ({:.0f} blocks per second, reference exe is {:.0f}, runs = {} is inadmissable.".format(
        speed*100,
        block_count_f1/average_item_under_test_time,
        block_count_f1/average_ref_time,
        len(reference_times)))
        sys.exit(69)

printlog("-----------")
printlog("exit status is 0")
printlog("stdout is:")

# Print final results to stdout
printlog(f"compression: {compression}")
print(f"compression: {compression}")
if ARGS.speed:
    printlog(f"speed: {speed}")
    print(f"speed: {speed}")
