import glob, os, sys, time
import openpyxl, uno
from com.sun.star.beans import PropertyValue

ctx = uno.getComponentContext()
resolver = ctx.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", ctx)
for _ in range(60):
    try:
        remote = resolver.resolve("uno:socket,host=127.0.0.1,port=2002;urp;StarOffice.ComponentContext")
        break
    except Exception:
        time.sleep(1)
desktop = remote.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", remote)
hidden = PropertyValue(); hidden.Name = "Hidden"; hidden.Value = True
for path in sorted(glob.glob(os.path.join(sys.argv[1], "*.xlsx"))):
    saved = openpyxl.load_workbook(path, data_only=True)
    formulas = openpyxl.load_workbook(path)
    doc = desktop.loadComponentFromURL("file://" + path, "_blank", 0, (hidden,))
    doc.calculateAll()
    same, differ = 0, []
    for sheet in formulas:
        for row in sheet.iter_rows():
            for cell in row:
                if cell.data_type != "f":
                    continue
                live = doc.Sheets.getByName(sheet.title).getCellByPosition(cell.column - 1, cell.row - 1)
                was = saved[sheet.title][cell.coordinate].value
                now = "error %d" % live.getError() if live.getError() else live.getValue()
                close = isinstance(was, (int, float)) and isinstance(now, float) and abs(was - now) <= 1e-9 * max(1, abs(now))
                if close:
                    same += 1
                else:
                    differ.append("%s!%s %s saved %r, recalculated %r" % (sheet.title, cell.coordinate, cell.value, was, now))
    doc.close(True)
    print(os.path.basename(path), "saved values that hold:", same, "| that do not:", len(differ))
    for line in differ[:8]:
        print("   ", line)
desktop.terminate()
