"""Initial interface for the first Red stage."""
class Error(Exception): pass
class Promo: pass
class Pricing: pass
class Store: pass
class Service: pass
def calculate(*args): raise NotImplementedError
def validate(*args): raise NotImplementedError
