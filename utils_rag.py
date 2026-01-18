def format_symbol(node_type, symbol):
    if node_type == "clause":
        return f"Khoản {symbol}"
    elif node_type == "point":
        return f"Điểm {symbol}"
    elif node_type == "amend_supplement":
        return f"Sửa đổi, bổ sung {symbol}"
    else:
        return symbol
    
