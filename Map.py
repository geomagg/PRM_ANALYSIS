def Map(app):
    from prmMenu import MainWindow
    # set up QGIS
    app.setPrefixPath("/usr", True)
    app.initQgis()

    # set the main window and show it
    mw = MainWindow()
    mw.showMaximized()
    app.exec_()
