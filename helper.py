import os
def get_all_files(directory, extensions=None):
    files = []
    for filename in os.listdir(directory):
        path = os.path.join(directory, filename)
        if os.path.isfile(path):
            if extensions:
                if any(filename.lower().endswith(ext.lower()) for ext in extensions):
                    files.append(path)
            else:
                files.append(path)
    return files

if __name__ == "__main__":
    folder = "relationships"
    json_files = get_all_files(folder, extensions=[".json"])
    print(json_files)