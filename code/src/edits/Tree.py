class Tree:
    def __init__(self, label, children, text, lineno, index_range):
        """
        Init a tree.
        :param label: the AST node type
        :param children: the children AST nodes
        :param text: the code associated with the current AST node
        :param lineno: the line number in the AST file
        :param index_range: the range of the AST node
        """
        self.label = label
        self.children = children
        self.text = text
        self.lineno = lineno
        self.index_range = index_range

    def pre_order(self):
        print(self.label, self.text, self.lineno)
        for c in self.children:
            c.pre_order()

    def bfs(self):
        print(self.label, self.text)
        queue = self.children
        while len(queue) > 0:
            print(queue[0].label, queue[0].text)
            queue += queue[0].children
            queue.pop(0)

    def is_leaf_node(self):
        if len(self.children) == 0:
            return True
        return False

    def is_parent_node_of(self, node):
        if node in self.children:
            return True
        # for c in self.children:
        #     if c.label == node.label and c.text == node.text:
        #         return True
        return False

    def is_ancestor_of(self, node):
        if self.is_parent_node_of(node):
            return True
        for c in self.children:
            if c.is_ancestor_of(node):
                return True
        return False

    def get_parent_by_node(self, node):
        for c in self.children:
            if c.is_parent_node_of(node):
                return c
            n = c.get_parent_by_node(node)
            if n is not None:
                return n
        return None

    def get_tree_by_label(self, label: str):
        """
        Return tree by the node label.
        """
        if self.label == label:
            return self
        for c in self.children:
            res = c.get_tree_by_label(label)
            if res is not None:
                return res
        return None

    def get_tree_by_text(self, text: str):
        """
        Return tree by the node text.
        """
        if self.text == text:
            return self
        for c in self.children:
            res = c.get_tree_by_text(text)
            if res is not None:
                return res
        return None

    def get_tree_by_line(self, lineno: int):
        """
        Return tree by line number.
        """
        if self.lineno == lineno:
            return self
        for c in self.children:
            res = c.get_tree_by_line(lineno)
            if res is not None:
                return res
        return None