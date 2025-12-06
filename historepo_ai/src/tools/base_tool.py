class BaseTool:
    def __init__(self):
        self.name = "BaseTool"
    
    def execute(self, *args, **kwargs):
        raise NotImplementedError("Subclasses should implement this method.")
    
    def get_name(self):
        return self.name
    
    def set_name(self, name):
        self.name = name