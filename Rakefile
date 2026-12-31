require "rake/testtask"
require "rbconfig"
require "fileutils"

ROOT = __dir__.freeze

# SketchUp's newest Plugins directory on this machine. Override with
# SKETCHUP_PLUGINS_DIR (tests, CI, non-standard installations).
def sketchup_plugins_dir
  override = ENV["SKETCHUP_PLUGINS_DIR"]
  return File.expand_path(override) if override && !override.strip.empty?

  base = if Gem.win_platform?
           File.join(ENV["APPDATA"] || File.join(Dir.home, "AppData", "Roaming"), "SketchUp")
         elsif RUBY_PLATFORM =~ /darwin/
           File.join(Dir.home, "Library", "Application Support", "SketchUp")
         else
           File.join(Dir.home, ".config", "SketchUp")
         end
  candidates = Dir.glob(File.join(base, "SketchUp *", "SketchUp", "Plugins")).sort.reverse
  candidates.first || File.join(base, "SketchUp 2027", "SketchUp", "Plugins")
end

namespace :plugin do
  desc "Build the SketchUp .rbz from mcp_for_sketchup (uses repo-root VERSION)"
  task :build do
    Dir.chdir(File.join(ROOT, "mcp_for_sketchup")) do
      sh(RbConfig.ruby, "package.rb")
    end
  end

  desc "Build and install the .rbz into the newest SketchUp Plugins directory"
  task install: :build do
    require "zip"

    version = File.read(File.join(ROOT, "VERSION")).strip
    rbz = File.join(ROOT, "mcp_for_sketchup", "mcp_for_sketchup_v#{version}.rbz")
    abort "missing built artifact: #{rbz}" unless File.file?(rbz)

    plugins_dir = sketchup_plugins_dir
    FileUtils.mkdir_p(plugins_dir)
    # Replace the previous development install completely: old signed .rbe
    # files beside new .rb files break SketchUp's extension loader.
    FileUtils.rm_rf(File.join(plugins_dir, "mcp_for_sketchup"))
    FileUtils.rm_f(File.join(plugins_dir, "mcp_for_sketchup.rb"))
    Zip::File.open(rbz) do |zip|
      zip.each do |entry|
        destination = File.join(plugins_dir, entry.name)
        if entry.directory?
          FileUtils.mkdir_p(destination)
        else
          FileUtils.mkdir_p(File.dirname(destination))
          File.binwrite(destination, entry.get_input_stream.read)
        end
      end
    end
    puts "Installed mcp_for_sketchup v#{version} to #{plugins_dir}"
    puts "Restart SketchUp to load the installed extension."
  end
end

Rake::TestTask.new(:test) do |t|
  t.libs   << "test"
  t.test_files = FileList["test/test_*.rb"]
  t.verbose = true
end

task default: :test
