pkgdatadir = join_paths(get_option('prefix'), get_option('datadir'), meson.project_name())

# GSettings Schema
install_data('com.github.mclellac.CacheFlow.gschema.xml',
  install_dir: join_paths(get_option('datadir'), 'glib-2.0', 'schemas')
)

# Also compile the schema for local development
gnome.compile_schemas()

# Desktop File
i18n.merge_file(
  input: 'com.github.mclellac.CacheFlow.desktop.in',
  output: 'com.github.mclellac.CacheFlow.desktop',
  type: 'desktop',
  po_dir: '../po',
  install: true,
  install_dir: join_paths(get_option('datadir'), 'applications')
)

# AppStream MetaInfo
appstream_file = i18n.merge_file(
  input: 'com.github.mclellac.CacheFlow.metainfo.xml.in',
  output: 'com.github.mclellac.CacheFlow.metainfo.xml',
  po_dir: '../po',
  install: true,
  install_dir: join_paths(get_option('datadir'), 'metainfo')
)

appstreamcli = find_program('appstreamcli', required: false, disabler: true)
test('Validate appstream file', appstreamcli,
  args: ['validate', '--no-net', '--explain', appstream_file]
)

# Icons (scalable and symbolic)
subdir('icons')
