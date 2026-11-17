# Technical Setup and Troubleshooting Guide

## 1. Power BI on Apple Mac Systems
Power BI Desktop is exclusively compiled for Windows OS. If you are operating on macOS:
1. **Virtual Machine Option:** Install Windows 11 on ARM via Parallels Desktop or UTM.
2. **Download Power BI Desktop:** Within the virtualized Windows environment, navigate to the official Microsoft download page.
3. **Hardware Requirements:** Ensure at least 8 GB of unified memory is allocated to the virtual machine.

## 2. Power Pivot Activation in Microsoft Excel
If Power Pivot is absent from your Excel ribbon:
1. Navigate to **File** -> **Options** -> **Add-ins**.
2. In the **Manage** drop-down box at the bottom, select **COM Add-ins** and click **Go**.
3. Check the box for **Microsoft Power Pivot for Excel** and click **OK**.
4. The Power Pivot tab will now appear on your ribbon.

## 3. Resolving Python Package Version Conflicts
If pip fails with environment restriction or access error:
1. Always use `python -m pip install <package>` instead of direct `pip` binary invocations.
2. Ensure you are running within an isolated virtual environment (`.venv`).
