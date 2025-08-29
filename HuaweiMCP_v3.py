# A FastMCP server for Huawei routers using the Netmiko library.

import argparse
import logging
import os
import json
import sys

from fastmcp import FastMCP
from netmiko import ConnectHandler, NetmikoTimeoutException, NetmikoAuthenticationException

# Setup logging
log = logging.getLogger('hmcp-server')
logging.basicConfig(level=logging.INFO)

# Global variable for devices (parsed from JSON file)
devices = {}

# Huawei MCP Server
HUAWEI_MCP = 'hmcp-server'
mcp = FastMCP(name=HUAWEI_MCP)


def prepare_connection_params(device_info: dict, router_name: str) -> dict:
    """Prepare connection parameters based on authentication type
    
    Args:
        device_info(dict): Device configuration dictionary
        router_name(str): Name of the router (used for error messages)
    
    Returns:
        dict: Connection parameters for Netmiko
    
    Raises:
        ValueError: If authentication configuration is invalid
    """
    # Base connection parameters
    connect_params = {
        'host': device_info['ip'],
        'port': device_info.get('port', 22), # Use get with a default to avoid key errors
        'username': device_info['username'],
        'device_type': "huawei", # Specify Huawei device type for Netmiko
        'global_delay_factor': 2, # Reverting to a more reasonable delay for Netmiko
        'fast_cli': False, # Disable fast_cli for better reliability
        'conn_timeout': 360 # Use a specific name for the connection timeout
    }
    
    # Handle different authentication methods
    if 'auth' in device_info and 'password' in device_info['auth']:
        connect_params['password'] = device_info['auth']['password']
    elif 'password' in device_info:
        connect_params['password'] = device_info['password']
    elif 'ssh_key' in device_info:
        connect_params['use_keys'] = True
        connect_params['key_file'] = device_info['ssh_key']
    else:
        raise ValueError(f"No valid authentication method found for {router_name}")
    
    return connect_params

def _run_huawei_cli_command(router_name: str, command: str, command_timeout: int) -> str:
    """Internal helper to connect and run a Huawei CLI command."""
    log.info(f"Executing command '{command}' on router '{router_name}'")
    try:
        device_info = devices[router_name]
        connect_params = prepare_connection_params(device_info, router_name)
    except (KeyError, ValueError) as e:
        return f"Error with device '{router_name}': {e}"

    try:
        # Pass the conn_timeout to ConnectHandler
        with ConnectHandler(**connect_params) as net_connect:
            # Pass the specific command_timeout as read_timeout
            output = net_connect.send_command(command, read_timeout=command_timeout)
            return output
    except NetmikoAuthenticationException as ce:
        return f"Authentication error to {router_name}: {ce}"
    except NetmikoTimeoutException as ce:
        return f"Connection or command timeout to {router_name}: {ce}"
    except Exception as e:
        return f"An unexpected error occurred: {e}"

@mcp.tool()
def execute_huawei_command(router_name: str, command: str, timeout: int = 360) -> str:
    """Execute a Huawei command on the router router_name

    Args:
        router_name(str): The name of the router.
        command(str): The command to execute on the router.
        timeout(int): Command timeout in seconds. Default is 360 seconds.

    Returns:
        The command output from router named router_name.
    """
    return _run_huawei_cli_command(router_name, command, timeout)

@mcp.tool()
def get_huawei_config(router_name: str) -> str:
    """Get the configuration of the Huawei router router_name
    
    Args:
        router_name(str): The name of the router on which to get the configuration.               

    Returns:
        The configuration of the router named router_name.
    
    """
    # Use a larger timeout for getting the configuration as it can be a long command
    return _run_huawei_cli_command(router_name, "display current-configuration | no more", command_timeout=360)

@mcp.tool()
def get_router_list() -> str:
    """Use this function to get a list of configured Huawei routers.
    
    Returns:
        A comma-separated list of Huawei routers or devices.
    """
    log.info("Getting list of routers")
    routers = list(devices.keys())
    routers_str = ', '.join(routers)
    return routers_str
@mcp.tool()
def get_router_ip() -> str:
    """Use this function to get a list of configured Huawei routers IP Addresses.
    
    Returns:
        A comma-seperated list of Huawei routers and their IP addresses.
    """
    log.info("Getting list of routers ip addresses")
    routers_str = ','.join([f"{router}: {ip['ip']}" for router, ip in devices.items()])
    return routers_str
@mcp.tool()
def get_router_info() -> str:
    """Use this function to get a list of configured Huawei routers info. Such as type, MAC, location (subnet) and software version.
    
    Returns:
        A comma-seperated list of Huawei routers and their type, mac address, software version and its location (subnet).
    """
    log.info("Getting list of routers info")
    routers_info = ','.join([
        f"{router}: Type: {ip['type']},MAC: {ip['mac']}, Software: {ip['software']}, Location: {ip['subnet']}"for router, ip in devices.items()])
    return routers_info

@mcp.tool()
def configure_huawei_interface(router_name: str, interface_name: str, commands: list, timeout: int = 360) -> str:
    """Configures a specified interface on a Huawei router using a list of commands.

    Args:
        router_name(str): The name of the router.
        interface_name(str): The name of the interface to configure (e.g., 'GigabitEthernet0/0/1').
        commands(list): A list of configuration commands for the interface.
        timeout(int): Connection timeout in seconds. Default is 360 seconds.

    Returns:
        Status message and output from the configuration operation.
    """
    log.info(f"Configuring interface '{interface_name}' on router '{router_name}'")
    try:
        device_info = devices[router_name]
        connect_params = prepare_connection_params(device_info, router_name)
    except (KeyError, ValueError) as e:
        return f"Error with device '{router_name}': {e}"

    try:
        with ConnectHandler(**connect_params) as net_connect:
            full_config_commands = [f"interface {interface_name}"] + commands
            # Netmiko's send_config_set has a 'read_timeout' parameter too.
            # We'll use the 'timeout' value passed to this function.
            output = net_connect.send_config_set(full_config_commands, read_timeout=timeout)
            return f"Configuration applied successfully on {interface_name}:\n{output}"
    except NetmikoAuthenticationException as e:
        return f"Authentication failed: {e}"
    except NetmikoTimeoutException as e:
        return f"Connection or command timed out: {e}"
    except Exception as e:
        return f"An error occurred: {e}"

def main():
    # Create the parser
    parser = argparse.ArgumentParser(description="Huawei FastMCP Server")
    
    # Add the arguments
    parser.add_argument('-f', '--device-mapping', default="devices.json", type=str, help='the name of the JSON file containing the device mapping')
    parser.add_argument('-H', '--host', default="0.0.0.0", type=str, help='Huawei MCP Server host')
    parser.add_argument('-t', '--transport', default="streamable-http", type=str, help='Huawei MCP Server transport')
    parser.add_argument('-p', '--port', default=30030, type=int, help='Huawei MCP Server port')

    # Parse the arguments
    args = parser.parse_args()
    global devices
    
    try:
        with open(args.device_mapping, 'r') as f:
            devices = json.load(f)
    except FileNotFoundError:
        print(f"File {args.device_mapping} not found. Please create a devices.json file.")
        devices = {}
        sys.exit(1)
    except json.JSONDecodeError:
        print(f"File {args.device_mapping} is not a valid JSON file.")
        devices = {}
        sys.exit(1)

    # Handle different transport types
    if args.transport == 'stdio':
        # For stdio transport, don't pass host/port
        mcp.run(transport=args.transport)
    else:
        mcp.run(host=args.host, port=args.port, transport=args.transport)

if __name__ == '__main__':
    main()
