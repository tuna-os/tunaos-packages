# From Fedora's spirv-llvm-translator.spec (dist-git bbbf3f904b79). EL10 ships
# LLVM 23 but only EPEL's translator for LLVM 15, and mesa-aurora's Rusticl and
# shader precompiler need the one that matches the system LLVM.
# The SPIRV-Headers commit the release's spirv-headers-tag.conf names. EL10's
# spirv-headers predates enums the translator uses.
%global headers_commit 5c6004e758e0c80185ef2cee93ae5c10fa342a5b

Name:           spirv-llvm-translator
Version:        23.1.4
Release:        1%{?dist}
Summary:        LLVM to SPIRV Translator

License:        NCSA
URL:            https://github.com/KhronosGroup/SPIRV-LLVM-Translator
Source0:        https://codeload.github.com/KhronosGroup/SPIRV-LLVM-Translator/tar.gz/refs/tags/v%{version}#/%{name}-%{version}.tar.gz
Source1:        https://codeload.github.com/KhronosGroup/SPIRV-Headers/tar.gz/%{headers_commit}#/SPIRV-Headers-%{headers_commit}.tar.gz

BuildRequires:  cmake
BuildRequires:  gcc
BuildRequires:  gcc-c++
BuildRequires:  libffi-devel
BuildRequires:  libxml2-devel
BuildRequires:  llvm-devel
BuildRequires:  llvm-static
BuildRequires:  ninja-build
BuildRequires:  spirv-tools-devel
BuildRequires:  zlib-ng-compat-devel

%description
Khronos LLVM to SPIRV Translator: a library Mesa uses to turn LLVM IR into
SPIR-V, and the standalone llvm-spirv tool.

%package devel
Summary: Development files for LLVM to SPIRV Translator
Requires: %{name}%{?_isa} = %{version}-%{release}

%description devel
Libraries and headers for developing against %{name}.

%package tools
Summary: Standalone llvm to spirv translator tool
Requires: %{name}%{?_isa} = %{version}-%{release}

%description tools
The standalone llvm-spirv tool.

%prep
%autosetup -n SPIRV-LLVM-Translator-%{version} -p1 -a1

%build
%cmake -GNinja \
       -DLLVM_BUILD_TOOLS=ON \
       -DCMAKE_BUILD_TYPE=RelWithDebInfo \
       -DCMAKE_INSTALL_RPATH:BOOL=";" \
       -DLLVM_DIR="%{_libdir}/cmake/llvm/" \
       -DLLVM_LIBDIR_SUFFIX=64 \
       -DLLVM_EXTERNAL_PROJECTS="SPIRV-Headers" \
       -DLLVM_EXTERNAL_SPIRV_HEADERS_SOURCE_DIR="$PWD/SPIRV-Headers-%{headers_commit}"
%cmake_build

%install
%cmake_install

%files
%license LICENSE.TXT
%doc README.md
%{_libdir}/libLLVMSPIRVLib.so.*

%files tools
%{_bindir}/llvm-spirv

%files devel
%{_includedir}/LLVMSPIRVLib/
%{_libdir}/libLLVMSPIRVLib.so
%{_libdir}/pkgconfig/LLVMSPIRVLib.pc

%changelog
* Thu Dec 24 2026 TunaOS <noreply@tunaos.org> - 23.1.4-1
- EL10 rebuild for LLVM 23, for mesa-aurora
