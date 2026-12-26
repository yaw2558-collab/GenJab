@echo off
rem GenJab with dual-GPU split: diffusion on GPU0, text encoder on GPU1
set GENJAB_BACKEND=diffusion=vulkan0,te=vulkan1
start "GenJab" "%~dp0dist\GenJab.exe"
