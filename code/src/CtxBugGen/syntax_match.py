import logging
import re

from edits.parse_edits import EditParser
from edits.Tree import Tree
from edits.TreeConstructor import TreeConstructor

from utils import LogUtils

logger = LogUtils.get_logger(__name__, logging.INFO)

class SyntaxMatcher:
    """
    Annotates the goal edit trees with matches of code elements in the original
    and the actual changed code.
    """
    def __init__(self, parser: EditParser):
        self.parser = parser  # parse the diff between correct code and its variant

    def annotate(self, perturbed_items, edit_trees):
        items_with_matches = self.find_matched_nodes(perturbed_items, edit_trees)
        for item in items_with_matches:
            node_o = item['node']
            _, start_idx, end_idx = TreeConstructor.parse_node(node_o)
            # logger.debug(f"str match start for {node_o}")
            if 'matched' in item:
                node_n = item['matched']
                lineno_o = self.parser.get_lineno_by_node(node_o, self.parser.ast_file_o)
                lineno_n = self.parser.get_lineno_by_node(node_n, self.parser.ast_file_n)
                tree_o = self.parser.ast_o.get_tree_by_line(lineno_o)
                tree_n = self.parser.ast_n.get_tree_by_line(lineno_n)
                text_o = self.get_normalized_text(tree_o, "", 0)
                text_n = self.get_normalized_text(tree_n, "", 0)
                if text_o is None or text_n is None:
                    _, start_idx_n, end_idx_n = TreeConstructor.parse_node(node_n)
                    text_o = re.sub(r'\s+', ' ', self.parser.code_o[start_idx:end_idx])
                    text_o = re.sub(r'\'', '"', text_o)
                    text_n = re.sub(r'\s+', ' ', self.parser.code_n[start_idx_n:end_idx_n])
                    text_n = re.sub(r'\'', '"', text_n)
                item['result'] = True if text_o == text_n else False
                continue
            # if no match node, check if delete actions perform
            for action in self.parser.diff['actions']:
                if 'delete' in action['action'] or 'update' in action['action'] or 'move' in action['action']:
                    _, tmp_start_idx, tmp_end_idx = TreeConstructor.parse_node(action['tree'])
                    # check if the action is overlapped with target node
                    if tmp_start_idx < end_idx and tmp_end_idx > start_idx:
                        item['result'] = False
            if 'result' not in item:
                raise NotImplementedError(item['node'])
        return items_with_matches

    def find_matched_nodes(self, perturbed_items, edit_trees):
        # Step 1: find its matched node in the new tree
        for item in perturbed_items:
            _, start_idx, end_idx = TreeConstructor.parse_node(item['node'])
            for match in self.parser.diff['matches']:
                _, src_start_idx, src_end_idx = TreeConstructor.parse_node(match['src'])
                if start_idx == src_start_idx and end_idx == src_end_idx:
                    item['matched'] = match['dest']
        # Step 2: if it is delete-then-insert, using its parent to find match.
        # However, there is little info for deleted nodes, so we use inserted nodes to find
        # matches reversely
        for edit in edit_trees['INS']:  # our concerned elements are inserted during infilling
            insertion_node = edit['action']['tree']
            index_range = self.find_index_range_in_original(edit)
            if index_range is not None:
                for item in perturbed_items:
                    if 'matched' not in item:
                        _, start_idx, end_idx = TreeConstructor.parse_node(item['node'])
                        if start_idx == index_range[0] and end_idx == index_range[1]:
                            item['matched'] = insertion_node
        return perturbed_items

    def find_index_range_in_original(self, edit):
        """
        Find the index range of the matched solution code for
        the insertion node in code variant.
        """
        if edit['type'] != 'INS':
            return None
        parent_node_o = self.get_parent_node_in_original(edit)
        if parent_node_o is None:
            return None
        # logger.debug(f"parent_node_o: {parent_node_o}")
        # find insertion point
        parent_lineno_o = EditParser.get_lineno_by_node(parent_node_o, self.parser.ast_file_o)
        parent_tree_o = self.parser.ast_o.get_tree_by_line(parent_lineno_o)
        # if parent tree is a block (the insertion is at statement level),
        # the insertion may have no matches (after step 1)
        if parent_tree_o.label == 'block':
            return None
        index_o = self.get_index_in_original_for_insertion(edit, parent_tree_o)
        if index_o == -1:  # if all nodes under the parent have matches
            logger.debug("No free nodes are matched under the parent.")
            node_o = parent_node_o
        else:
            node_o = self.parser.ast_file_o[parent_tree_o.children[index_o].lineno][1].strip()
        start_idx, end_idx = EditParser.get_indices_by_node(node_o)
        return [start_idx, end_idx]

    def get_parent_node_in_original(self, edit):
        if edit['type'] == 'INS':
            parent = edit['action']['parent']
            for match in self.parser.diff['matches']:
                if match['dest'] == parent:
                    return match['src']
            logger.debug(f"No parent node found for edit {edit['id']}: {edit['inserted']}.")
            return None
        else:
            raise NotImplementedError

    def get_index_in_original_for_insertion(self, edit, parent_tree_o):
        """
        Find the node index under its matched parent tree in the original code
        """
        # find the changed node after moving (because the MOV node in gumtree is on the old tree)
        if edit['type'] == 'MOV':
            node_o = edit['action']['tree']
            node_n = self.parser.get_updated_node(node_o)
        else:
            node_n = edit['action']['tree']
        logger.debug(f"Finding index for {node_n} of edit-{edit['id']}")
        # find the child node under original parent with match in the actual code
        has_match = [False] * len(parent_tree_o.children)
        for node_index, tmp_tree in enumerate(parent_tree_o.children):
            tmp_node = self.parser.ast_file_o[tmp_tree.lineno][1].strip()
            # logger.debug(f"The temporary visiting node (in original tree) is {tmp_node}.")
            for match in self.parser.diff['matches']:
                if match['src'] == tmp_node:
                    has_match[node_index] = True
        if all(has_match):  # no children or all children has matched
            return -1
        if sum(has_match) < len(has_match) - 1:
            logger.debug("Multiple free nodes found for matching.")
        return has_match.index(False)

    @staticmethod
    def get_normalized_text(tree: Tree, text: str, depth):
        if len(tree.children) == 0:
            if tree.label == 'string':
                text += SyntaxMatcher.normalize_quotes(tree.text)
            else:
                text += tree.text.strip()
        else:
            if len(tree.children) > 5:
                return None
            for child in tree.children:
                if depth > 3:
                    return None
                tmp_text = SyntaxMatcher.get_normalized_text(child, text, depth + 1)
                if tmp_text is None:
                    return None
                else:
                    text += tmp_text
        return text

    @staticmethod
    def normalize_quotes(text: str):
        match = re.fullmatch(r"^\s*(['\"]{1,3})(.*)\1\s*$", text, re.DOTALL)
        if match:
            original_quotes = match.group(1)
            replacement = '"' * len(original_quotes)
            return f"{replacement}{match.group(2)}{replacement}"
        return text