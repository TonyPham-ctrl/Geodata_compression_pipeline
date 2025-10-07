# Octree Alpha (Refactored)

This is a file-structure refactor of your original `octree_alpha` project into a conventional layout:

```
include/
  octree_alpha/
    *.h / *.hpp
    decomp/*.h
src/
  *.cpp
app/
  main.cpp
CMakeLists.txt
```

All logic is preserved; only `#include` paths were updated and minor header name typos normalized (e.g., `outputNode.hpp` -> `output_node.hpp`). Build with:

```
mkdir build && cd build
cmake ..
cmake --build . -j
./octree_alpha_app   # after build
```

You can include headers as: `#include "octree_alpha/compression.h"`, etc.
