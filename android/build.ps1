param(
    [string]$SdkRoot = ""
)
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$repo = Split-Path $here

if (-not $SdkRoot) {
    $SdkRoot = $env:ANDROID_SDK_ROOT
    if (-not $SdkRoot) {
        $local = [Environment]::GetFolderPath("LocalApplicationData")
        $SdkRoot = Join-Path $local "Temp\gigatool\android-sdk"
    }
}
$bt = Join-Path $SdkRoot "build-tools\34.0.0"
$androidJar = Join-Path $SdkRoot "platforms\android-34\android.jar"
if (-not (Test-Path $androidJar)) { throw "android.jar not found at $androidJar" }

# aapt2 and other native tools break on non-ASCII paths, so build in a temp mirror.
$temp = [System.IO.Path]::GetTempPath()
try {
    $fso = New-Object -ComObject Scripting.FileSystemObject
    $temp = $fso.GetFolder($temp).ShortPath
} catch { }
$work = Join-Path $temp "likefrag-android"
if (Test-Path $work) { [System.IO.Directory]::Delete($work, $true) }
New-Item -ItemType Directory -Force -Path $work | Out-Null
Copy-Item (Join-Path $here "java") $work -Recurse
Copy-Item (Join-Path $here "res") $work -Recurse
Copy-Item (Join-Path $here "AndroidManifest.xml") $work
$manifest = Join-Path $work "AndroidManifest.xml"
Copy-Item $androidJar (Join-Path $work "android.jar")
$androidJar = Join-Path $work "android.jar"

# JDK 17 is the tested toolchain for d8/apksigner; JDK 21+ may break R8.
$javaHome = $env:JAVA_HOME
if ($javaHome -and (Test-Path (Join-Path $javaHome "bin\javac.exe"))) {
    $javacExe = Join-Path $javaHome "bin\javac.exe"
    $keytoolExe = Join-Path $javaHome "bin\keytool.exe"
} else {
    $javacExe = "javac"
    $keytoolExe = "keytool"
}

$out = Join-Path $work "out"
New-Item -ItemType Directory -Force -Path (Join-Path $out "gen"), (Join-Path $out "classes"), (Join-Path $out "dex") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $repo "dist") | Out-Null

Write-Host "[1/6] aapt2 compile" -ForegroundColor Cyan
& (Join-Path $bt "aapt2.exe") compile --dir (Join-Path $work "res") -o (Join-Path $out "res.zip")
if ($LASTEXITCODE -ne 0) { throw "aapt2 compile failed" }

Write-Host "[2/6] aapt2 link" -ForegroundColor Cyan
& (Join-Path $bt "aapt2.exe") link -o (Join-Path $out "base.apk") `
    -I $androidJar `
    --manifest $manifest `
    -R (Join-Path $out "res.zip") `
    --java (Join-Path $out "gen") `
    --auto-add-overlay
if ($LASTEXITCODE -ne 0) { throw "aapt2 link failed" }

Write-Host "[3/6] javac" -ForegroundColor Cyan
$sources = @(Get-ChildItem (Join-Path $work "java") -Recurse -Filter *.java | ForEach-Object { $_.FullName })
$sources += @(Get-ChildItem (Join-Path $out "gen") -Recurse -Filter *.java | ForEach-Object { $_.FullName })
& $javacExe -encoding UTF-8 --release 8 -Xlint:-options -classpath $androidJar -d (Join-Path $out "classes") $sources
if ($LASTEXITCODE -ne 0) { throw "javac failed" }

Write-Host "[4/6] d8" -ForegroundColor Cyan
$classes = @(Get-ChildItem (Join-Path $out "classes") -Recurse -Filter *.class | ForEach-Object { $_.FullName })
& (Join-Path $bt "d8.bat") --lib $androidJar --min-api 21 --output (Join-Path $out "dex") $classes
if ($LASTEXITCODE -ne 0) { throw "d8 failed" }

Write-Host "[5/6] package + align" -ForegroundColor Cyan
Copy-Item (Join-Path $out "base.apk") (Join-Path $out "unaligned.apk") -Force
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [System.IO.Compression.ZipFile]::Open((Join-Path $out "unaligned.apk"), "Update")
[System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, (Join-Path $out "dex\classes.dex"), "classes.dex") | Out-Null
$zip.Dispose()
& (Join-Path $bt "zipalign.exe") -f -p 4 (Join-Path $out "unaligned.apk") (Join-Path $out "aligned.apk")
if ($LASTEXITCODE -ne 0) { throw "zipalign failed" }

Write-Host "[6/6] sign" -ForegroundColor Cyan
$ksRepo = Join-Path $here "likefrag-release.jks"
$ks = Join-Path $work "likefrag-release.jks"
if (Test-Path $ksRepo) {
    Copy-Item $ksRepo $ks
} else {
    $keytool = $keytoolExe
    & $keytool -genkeypair -v -keystore $ks -storepass likefrag -keypass likefrag `
        -alias likefrag -keyalg RSA -keysize 2048 -validity 10000 `
        -dname "CN=LikeFrag, O=LikeKprojects, C=RU" | Out-Null
    Copy-Item $ks $ksRepo
    Write-Host "new signing key created: $ksRepo"
}
$apkWork = Join-Path $work "LikeFrag-mobile.apk"
& (Join-Path $bt "apksigner.bat") sign --ks $ks --ks-pass pass:likefrag --key-pass pass:likefrag `
    --v1-signing-enabled true --v2-signing-enabled true --v3-signing-enabled true `
    --out $apkWork (Join-Path $out "aligned.apk")
if ($LASTEXITCODE -ne 0) { throw "apksigner failed" }

$apk = Join-Path $repo "dist\LikeFrag-mobile.apk"
Copy-Item $apkWork $apk -Force
& (Join-Path $bt "apksigner.bat") verify --print-certs $apk | Select-Object -First 3
& (Join-Path $bt "aapt2.exe") dump badging $apk | Select-String "package:|application-label:|sdkVersion|targetSdkVersion" | Select-Object -First 5

Write-Host ("done: {0} ({1} KB)" -f $apk, [math]::Round((Get-Item $apk).Length / 1KB)) -ForegroundColor Green
