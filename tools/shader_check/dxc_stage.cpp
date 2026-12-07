// Small command-line adapter for the public DXC compiler interface on macOS.
// Build with the upstream dxcapi.h and WinAdapter.h headers; all code below is FluidLab's.
#include <dxcapi.h>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <iterator>
#include <codecvt>
#include <locale>
#include <stdexcept>
#include <string>
#include <vector>

static void check(HRESULT status, const char* operation) {
    if (FAILED(status)) throw std::runtime_error(operation);
}

int main(int argc, char** argv) {
    try {
        if (argc < 6) throw std::runtime_error("usage: dxc_stage library source output compiler_arguments...");
        auto* lib = dlopen(argv[1], RTLD_NOW);
        if (!lib) throw std::runtime_error(dlerror());
        auto create = reinterpret_cast<DxcCreateInstanceProc>(dlsym(lib, "DxcCreateInstance"));
        if (!create) throw std::runtime_error("DXC public API unavailable");
        CComPtr<IDxcCompiler3> compiler;
        CComPtr<IDxcUtils> utils;
        CComPtr<IDxcIncludeHandler> includes;
        check(create(CLSID_DxcCompiler, IID_PPV_ARGS(&compiler)), "DXC compiler");
        check(create(CLSID_DxcUtils, IID_PPV_ARGS(&utils)), "DXC utilities");
        check(utils->CreateDefaultIncludeHandler(&includes), "DXC include handler");
        std::ifstream file(argv[2],std::ios::binary);
        if (!file) throw std::runtime_error("source missing");
        std::string source{std::istreambuf_iterator<char>(file), {}};
        DxcBuffer buffer{source.data(),source.size(),DXC_CP_UTF8};
        std::wstring_convert<std::codecvt_utf8<wchar_t>> converter;
        std::vector<std::wstring> arguments;
        for (int i=4; i<argc; i++) arguments.push_back(converter.from_bytes(argv[i]));
        std::vector<const wchar_t*> values;
        for (const auto& arg : arguments) values.push_back(arg.c_str());
        CComPtr<IDxcResult> result;
        check(compiler->Compile(&buffer, values.data(), values.size(), includes, IID_PPV_ARGS(&result)), "compile call");
        CComPtr<IDxcBlobEncoding> diagnostics;
        check(result->GetErrorBuffer(&diagnostics), "get diagnostics");
        if (diagnostics && diagnostics->GetBufferSize())
            std::cerr.write(static_cast<const char*>(diagnostics->GetBufferPointer()),diagnostics->GetBufferSize());
        HRESULT status;
        check(result->GetStatus(&status),"get compile status");
        check(status,"shader compilation failed");
        CComPtr<IDxcBlob> bytecode;
        check(result->GetResult(&bytecode),"get compiled shader");
        if (!bytecode || !bytecode->GetBufferSize()) throw std::runtime_error("empty output");
        std::ofstream output(argv[3],std::ios::binary);
        output.write(static_cast<const char*>(bytecode->GetBufferPointer()),bytecode->GetBufferSize());
        if (!output) throw std::runtime_error("failed to write bytecode");
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
    return 0;
}
