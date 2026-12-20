cmake_minimum_required(VERSION 3.16)
project(RoomCaptionsDecoder LANGUAGES C CXX)
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/bin")
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY_RELEASE "${CMAKE_BINARY_DIR}/bin")
# Only the CPU library. Do not build the examples or enable optional runtimes.
set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
foreach(option WHISPER_BUILD_TESTS WHISPER_BUILD_EXAMPLES WHISPER_BUILD_SERVER
        WHISPER_COREML WHISPER_OPENVINO WHISPER_SDL2 WHISPER_FFMPEG
        GGML_OPENMP GGML_BLAS GGML_ACCELERATE GGML_METAL GGML_CUDA GGML_VULKAN
        GGML_HIP GGML_SYCL GGML_RPC GGML_OPENCL GGML_CANN GGML_MUSA GGML_NATIVE
        GGML_CPU_KLEIDIAI GGML_CPU_HBM GGML_BACKEND_DL GGML_LLAMAFILE
        GGML_CCACHE GGML_WEBGPU GGML_ZDNN GGML_VIRTGPU GGML_VIRTGPU_BACKEND)
    set(${option} OFF CACHE BOOL "" FORCE)
endforeach()
add_subdirectory("../vendor/whisper.cpp" whisper EXCLUDE_FROM_ALL)
add_executable(roomcaptions-decoder decoder.cpp)
target_compile_features(roomcaptions-decoder PRIVATE cxx_std_17)
target_link_libraries(roomcaptions-decoder PRIVATE whisper)
