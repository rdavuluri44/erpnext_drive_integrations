cmake_minimum_required(VERSION 3.21)
cmake_policy(SET CMP0091 NEW)
project(wc LANGUAGES C CXX RC)

set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded")   # no Visual C++ files on the PC
set(WC_VERSION "0.0.0" CACHE STRING "x.y.z")
set(WC_NAME "WC" CACHE STRING "The program's name in Windows' own lists")
set(WC_ICON "" CACHE FILEPATH "wc.ico")

if(NOT EXISTS "${CEF_ROOT}/cmake/FindCEF.cmake")
  message(FATAL_ERROR "Give -DCEF_ROOT=<the folder tools/get_cef.py prints>")
endif()
list(APPEND CMAKE_MODULE_PATH "${CEF_ROOT}/cmake")
set(USE_ATL OFF CACHE BOOL "" FORCE)
find_package(CEF REQUIRED)
add_subdirectory("${CEF_LIBCEF_DLL_WRAPPER_PATH}" libcef_dll_wrapper)
add_logical_target(libcef_lib "${CEF_LIB_DEBUG}" "${CEF_LIB_RELEASE}")

set(PLAIN src/core/core.cc src/core/json.cc src/win/win.cc src/win/node.cc)
# Windows' message box is in a version of comctl32 that only wc.exe's manifest asks for: found when it is needed.
set(LIBS bcrypt comctl32 delayimp ole32 shell32 user32 wer)

# C++/WinRT needs exceptions, which CEF's settings switch off.
add_library(bluetooth OBJECT src/win/bluetooth.cc)
target_include_directories(bluetooth PRIVATE src)
target_compile_features(bluetooth PRIVATE cxx_std_20)
target_compile_options(bluetooth PRIVATE /EHsc /W4 /guard:cf)
target_compile_definitions(bluetooth PRIVATE NOMINMAX UNICODE _UNICODE)

string(REPLACE "." "," VERSION_NUMBERS "${WC_VERSION},0")
get_filename_component(ICON_FOLDER "${WC_ICON}" DIRECTORY)
# wc.dll, and for the end-to-end checks the same with a made-up camera and microphone: never in a package.
foreach(t wc wc-fake-media)
add_library(${t} MODULE src/main.cc src/app.cc src/client.cc src/bridge.cc src/wc.rc ${PLAIN} $<TARGET_OBJECTS:bluetooth>)
set_library_target_properties(${t})
target_include_directories(${t} PRIVATE src "${ICON_FOLDER}")
target_compile_features(${t} PRIVATE cxx_std_20)
target_compile_options(${t} PRIVATE $<$<COMPILE_LANGUAGE:CXX>:/guard:cf /Zi>)
target_compile_definitions(${t} PRIVATE WC_VERSION="${WC_VERSION}" WC_NAME="${WC_NAME}" WC_VERSION_NUMBERS=${VERSION_NUMBERS})
target_link_libraries(${t} PRIVATE libcef_lib libcef_dll_wrapper ${CEF_STANDARD_LIBS} ${LIBS} windowsapp)
target_link_options(${t} PRIVATE /guard:cf /CETCOMPAT /DEBUG /OPT:REF /OPT:ICF /PDBALTPATH:%_PDB% /DELAYLOAD:comctl32.dll)
endforeach()
target_compile_definitions(wc-fake-media PRIVATE WC_FAKE_MEDIA)

# ---- tests: never in the package ----
add_executable(unit tests/unit/unit.cc ${PLAIN})
add_executable(node-standin tests/e2e/node.cc)
add_executable(update-standin tests/e2e/update.cc)
foreach(t unit node-standin update-standin)
  target_include_directories(${t} PRIVATE src)
  target_compile_features(${t} PRIVATE cxx_std_20)
  target_compile_options(${t} PRIVATE /EHsc /W4 /WX)
  target_compile_definitions(${t} PRIVATE NOMINMAX UNICODE _UNICODE WC_APP_FOLDER="${CMAKE_CURRENT_SOURCE_DIR}")
  target_link_libraries(${t} PRIVATE ${LIBS} ws2_32)
  target_link_options(${t} PRIVATE /DELAYLOAD:comctl32.dll)
endforeach()
