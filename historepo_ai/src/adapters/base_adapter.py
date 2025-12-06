class BaseAdapter:
    def __init__(self):
        pass

    def initialize(self):
        raise NotImplementedError("Subclasses should implement this method.")

    def send_request(self, request):
        raise NotImplementedError("Subclasses should implement this method.")

    def receive_response(self, response):
        raise NotImplementedError("Subclasses should implement this method.")