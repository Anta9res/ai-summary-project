from version import __version__


def test_public_version_is_unified():
    import extensions
    import extensions.knowledge_graph
    import extensions.mindmap

    assert __version__ == "1.5.0"
    assert extensions.__version__ == __version__
    assert extensions.knowledge_graph.__version__ == __version__
    assert extensions.mindmap.__version__ == __version__
